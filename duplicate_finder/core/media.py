"""Approximate visual matches for review only."""
from pathlib import Path
from collections import defaultdict

import cv2
import numpy as np
from duplicate_finder.models import DuplicateGroup

IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}
VIDEOS = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v"}


def frames(path, positions):
    if Path(path).suffix.lower() in IMAGES:
        frame = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError("تصویر خوانده نشد")
        yield frame, 0
        return
    video = cv2.VideoCapture(path)
    try:
        count = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = video.get(cv2.CAP_PROP_FPS)
        if count < 1 or fps <= 0:
            raise ValueError("مدت ویدئو نامشخص است")
        for position in positions:
            video.set(cv2.CAP_PROP_POS_FRAMES, int(count * position))
            ok, frame = video.read()
            if not ok:
                raise ValueError("فریم خوانده نشد")
            yield frame, count / fps
    finally:
        video.release()


def thumbnail(path):
    frame, _ = next(frames(path, [.5]))
    ratio = min(640 / frame.shape[1], 420 / frame.shape[0], 1)
    small = cv2.resize(frame, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".png", small)[1].tobytes()


def signature(frame):
    small = cv2.resize(frame, (9, 8), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(int)
    bits = np.packbits(gray[:, 1:] - gray[:, :-1] > 3)
    return int.from_bytes(bits.tobytes(), "big"), small.mean(axis=(0, 1))


def find_media(files, check, errors):
    # Index representative hashes by population count to prune distant matches.
    index = defaultdict(list)
    groups = []
    for item in files:
        check()
        suffix = Path(item.path).suffix.lower()
        if suffix not in IMAGES | VIDEOS:
            continue
        try:
            samples = []
            for frame, duration in frames(item.path, [.15, .5, .85]):
                check()
                samples.append(signature(frame))
        except (ValueError, OSError, cv2.error, OverflowError) as exc:
            errors.append(f"{item.path}: {exc}")
            continue
        weight = samples[0][0].bit_count()
        candidates = (entry for n in range(weight - 7, weight + 8)
                      for entry in index[len(samples), n])
        for reference, seconds, group in candidates:
            if abs(duration - seconds) > max(.4, seconds * .02):
                continue
            if all((a ^ b).bit_count() <= 7 and abs(c - d).max() < 24
                   for (a, c), (b, d) in zip(samples, reference)):
                group.append(item)
                break
        else:
            group = [item]
            index[len(samples), weight].append((samples, duration, group))
            groups.append(group)
    return [DuplicateGroup(group, exact=False) for group in groups if len(group) > 1]
