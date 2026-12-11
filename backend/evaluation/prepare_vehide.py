"""Convert official VehiDE polygons to YOLO segmentation without altering the source."""

import argparse
import json
import math
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from PIL import Image

CLASSES = {
    "tray_son": "paint_scratch",
    "mop_lom": "dent",
    "rach": "tear",
    "be_den": "broken_light",
    "mat_bo_phan": "missing_part",
    "thung": "hole",
    "vo_kinh": "broken_glass",
}
SEED = "claimlens-vehide-seg-v1"
SOURCE_SPLITS = {
    "train": ("0Train_via_annos.json", "image"),
    "val": ("0Val_via_annos.json", "validation"),
}


def digest(value):
    return sha256(value).hexdigest()


def stable_key(name, seed=SEED):
    return digest(f"{seed}:{name}".encode())


@dataclass
class Photo:
    name: str
    path: str
    sha256: str
    phash: int
    labels: list[str]
    source: str


class Corpus:
    def __init__(self, path):
        self.root = Path(path)
        self.archive = ZipFile(path) if self.root.is_file() else None
        files = (
            self.archive.namelist()
            if self.archive
            else (
                entry.relative_to(self.root).as_posix()
                for entry in self.root.rglob("*")
                if entry.is_file()
            )
        )
        self.entries = defaultdict(list)
        for name in files:
            self.entries[PurePosixPath(name).name].append(name)

    def read(self, name):
        return (
            self.archive.read(name) if self.archive else (self.root / name).read_bytes()
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.archive:
            self.archive.close()


def label(region, size):
    category = region.get("class")
    if category not in CLASSES:
        raise ValueError("unknown_class")
    x, y = region.get("all_x", []), region.get("all_y", [])
    if len(x) != len(y) or len(x) < 3:
        raise ValueError("invalid_vertex_count")
    width, height = size
    points = []
    for a, b in zip(x, y, strict=True):
        if (
            type(a) not in {int, float}
            or type(b) not in {int, float}
            or not math.isfinite(a)
            or not math.isfinite(b)
        ):
            raise ValueError("nonfinite_vertex")
        if not 0 <= a <= width or not 0 <= b <= height:
            raise ValueError("outside_image")
        point = (a / width, b / height)
        if not points or point != points[-1]:
            points.append(point)
    if points and points[0] == points[-1]:
        points.pop()
    if len(set(points)) < 3:
        raise ValueError("degenerate_polygon")
    area = abs(
        sum(
            a * d - b * c
            for (a, b), (c, d) in zip(points, points[1:] + points[:1], strict=True)
        )
    )
    if area * width * height < 2:
        raise ValueError("degenerate_polygon")
    coordinates = " ".join(f"{coord:.8f}" for point in points for coord in point)
    return f"{list(CLASSES).index(category)} {coordinates}"


def difference_hash(image):
    thumbnail = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    values = list(thumbnail.getdata())
    return sum(
        1 << (row * 8 + column)
        for row in range(8)
        for column in range(8)
        if values[row * 9 + column] > values[row * 9 + column + 1]
    )


class DuplicateIndex:
    """Find exact hashes and every 64-bit dHash match within Hamming distance four."""

    def __init__(self):
        self.exact = set()
        self.bands = defaultdict(set)

    @staticmethod
    def keys(value):
        return [(index, (value >> (13 * index)) & 8191) for index in range(5)]

    def reason(self, photo):
        if photo.sha256 in self.exact:
            return "exact_duplicate"
        if any(
            (value ^ photo.phash).bit_count() <= 4
            for key in self.keys(photo.phash)
            for value in self.bands.get(key, ())
        ):
            return "near_duplicate"
        return None

    def add(self, photo):
        self.exact.add(photo.sha256)
        for key in self.keys(photo.phash):
            self.bands[key].add(photo.phash)


def source_inventory(corpus):
    counters = defaultdict(Counter)
    annotations = {}
    photos = []
    for source, (annotation, folder) in SOURCE_SPLITS.items():
        (annotation_path,) = corpus.entries[annotation]
        rows = json.loads(corpus.read(annotation_path))
        annotations[source] = digest(corpus.read(annotation_path))
        stats = counters[source]
        stats["entries"] = len(rows)
        for name, data in sorted(rows.items()):
            if (
                name != PurePosixPath(name).name
                or name != data.get("name")
                or not name.lower().endswith((".jpg", ".jpeg"))
            ):
                stats["invalid_filename"] += 1
                continue
            paths = [
                path
                for path in corpus.entries[name]
                if folder in PurePosixPath(path).parts[:-1]
            ]
            if len(paths) != 1:
                stats["missing_or_ambiguous_image"] += 1
                continue
            if not data.get("regions"):
                stats["unverified_empty"] += 1
                continue
            try:
                raw = corpus.read(paths[0])
                with Image.open(BytesIO(raw), formats=["JPEG"]) as image:
                    if min(image.size) < 10 or image.width * image.height > 12_000_000:
                        stats["unsupported_dimensions"] += 1
                        continue
                    if image.getexif().get(274, 1) != 1:
                        stats["non_identity_exif_excluded"] += 1
                        continue
                    # Reject the whole image if any region is invalid. A dropped
                    # annotation would turn a real damage into background.
                    labels = [label(region, image.size) for region in data["regions"]]
                    image.draft("L", (64, 64))
                    phash = difference_hash(image)
            except ValueError as error:
                stats[
                    str(error)
                    if str(error)
                    in {
                        "unknown_class",
                        "invalid_vertex_count",
                        "nonfinite_vertex",
                        "outside_image",
                        "degenerate_polygon",
                    }
                    else "decode_error"
                ] += 1
                continue
            except OSError:
                stats["decode_error"] += 1
                continue
            photos.append(Photo(name, paths[0], digest(raw), phash, labels, source))
        yield source, photos, stats, annotations[source], tuple(rows)
        photos = []


def prepare(
    input_path,
    output,
    *,
    train_limit=384,
    tune_limit=128,
    include_test=False,
    audit_only=False,
):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    with Corpus(input_path) as corpus:
        train_source, validation_source = source_inventory(corpus)
        training_index = DuplicateIndex()
        validation_index = DuplicateIndex()
        baseline_index = DuplicateIndex()
        train, tune, test = [], [], []
        excluded = defaultdict(Counter)
        train_photos = train_source[1]
        validation_photos = validation_source[1]
        prior = set(
            sorted(
                validation_source[4],
                key=lambda name: stable_key(name, "claimlens-vehide-v1"),
            )[:16]
        )
        for photo in validation_photos:
            if photo.name in prior:
                baseline_index.add(photo)
        for photo in sorted(train_photos, key=lambda item: stable_key(item.name)):
            reason = training_index.reason(photo)
            if reason:
                excluded["train"][reason] += 1
                continue
            train.append(photo)
            training_index.add(photo)
        # Assign an entire near-duplicate group to a single retained representative.
        # Removing every directly matching later photo prevents cross-split pairs
        # within the declared dHash radius without relying on semantic labels.
        for photo in sorted(validation_photos, key=lambda item: stable_key(item.name)):
            if photo.name in prior or baseline_index.reason(photo):
                excluded["validation"]["initial_benchmark_or_neighbor"] += 1
                continue
            reason = training_index.reason(photo) or validation_index.reason(photo)
            if reason:
                excluded["validation"][reason] += 1
                continue
            validation_index.add(photo)
            target = (
                test
                if int(stable_key(photo.name, SEED + ":split")[:8], 16) % 4 == 0
                else tune
            )
            target.append(photo)
        if not train or not tune or len(test) < 100:
            raise ValueError("Official splits do not provide enough independent photos")
        selected = {
            "train": train[: train_limit or None],
            "val": tune[: tune_limit or None],
            "test": test,
        }
        available = {"train": train, "val": tune, "test": test}
        summary = {
            "dataset": "hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection/versions/1",
            "license_metadata": "Apache 2.0",
            "seed": SEED,
            "classes": CLASSES,
            "source_annotation_sha256": {
                row[0]: row[3] for row in (train_source, validation_source)
            },
            "source_audit": {
                row[0]: row[2] for row in (train_source, validation_source)
            },
            "exclusions": dict(excluded),
            "initial_benchmark_excluded": len(prior),
            "duplicate_method": "SHA-256 and 64-bit dHash Hamming <= 4",
            "negative_images_added": 0,
            "materialized_test": include_test and not audit_only,
            "splits": {},
        }
        private = {}
        for split, photos in selected.items():
            summary["splits"][split] = {
                "available": len(available[split]),
                "selected": len(photos),
                "regions_by_class": dict(
                    sorted(
                        Counter(
                            list(CLASSES.values())[int(row.split()[0])]
                            for photo in photos
                            for row in photo.labels
                        ).items()
                    )
                ),
                "selection_sha256": digest(
                    "\n".join(photo.sha256 for photo in photos).encode()
                ),
            }
            # Keep example identities outside the publication artifacts.
            private[split] = [asdict(photo) for photo in photos]
            if audit_only or (split == "test" and not include_test):
                continue
            images, labels = output / "images" / split, output / "labels" / split
            images.mkdir(parents=True)
            labels.mkdir(parents=True)
            for index, photo in enumerate(photos):
                stem = f"{index:05d}"
                (images / f"{stem}.jpg").write_bytes(corpus.read(photo.path))
                (labels / f"{stem}.txt").write_text(
                    "\n".join(photo.labels) + "\n", encoding="utf-8"
                )
        yaml = {
            "path": str(output.resolve()),
            "train": "images/train",
            "val": "images/val",
            "names": list(CLASSES.values()),
        }
        if include_test and not audit_only:
            yaml["test"] = "images/test"
        for name, payload in (
            ("manifest.json", summary),
            ("inventory-private.json", private),
            ("data.yaml", yaml),
        ):
            (output / name).write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--train-limit", type=int, default=384)
    parser.add_argument("--tune-limit", type=int, default=128)
    parser.add_argument("--include-test", action="store_true")
    parser.add_argument("--audit-only", action="store_true")
    args = parser.parse_args()
    if min(args.train_limit, args.tune_limit) < 0:
        parser.error("Limits require a positive count or zero for all")
    print(
        json.dumps(
            prepare(
                args.input,
                args.output,
                train_limit=args.train_limit,
                tune_limit=args.tune_limit,
                include_test=args.include_test,
                audit_only=args.audit_only,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
