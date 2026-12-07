import io
import json
import math
import threading
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

_lock = threading.Lock()
_hand_lock = threading.Lock()


class DetectorUnavailable(RuntimeError):
    pass


def is_v_sign(landmarks, size):
    width, height = size
    points = [(point.x * width, point.y * height) for point in landmarks]
    wrist = points[0]
    palm = math.dist(wrist, points[9])
    if palm < 8 or not math.isfinite(palm):
        return False

    def straight(base, joint, tip):
        a, b, c = (points[index] for index in (base, joint, tip))
        first = (b[0] - a[0], b[1] - a[1])
        second = (c[0] - b[0], c[1] - b[1])
        length = math.hypot(*first) * math.hypot(*second)
        return length > 0 and math.sumprod(first, second) / length >= 0.8

    def extended(base):
        return (
            straight(base, base + 1, base + 3)
            and math.dist(wrist, points[base + 3]) > math.dist(wrist, points[base + 1]) + palm * 0.2
        )

    def folded(base):
        return (
            not straight(base, base + 1, base + 3)
            and math.dist(wrist, points[base + 3]) < math.dist(wrist, points[base + 1]) + palm * 0.15
        )

    return (
        extended(5)
        and extended(9)
        and folded(13)
        and folded(17)
        and math.dist(points[8], points[12]) >= palm * 0.35
    )


def detect_v_sign(image):
    if not _hand_lock.acquire(blocking=False):
        return False
    try:
        import mediapipe as mp

        frame = image.copy()
        frame.thumbnail((640, 640))
        with mp.solutions.hands.Hands(
            static_image_mode=True,
            max_num_hands=2,
            model_complexity=0,
            min_detection_confidence=0.6,
        ) as hands:
            result = hands.process(np.asarray(frame))
    except Exception as exc:
        raise DetectorUnavailable("Gesture detection is unavailable. You can still select Take photo.") from exc
    finally:
        _hand_lock.release()
    return any(is_v_sign(hand.landmark, frame.size) for hand in result.multi_hand_landmarks or [])


def number(value, low, high, label):
    try:
        if isinstance(value, bool):
            raise TypeError
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{label}: enter a number.")
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{label}: must be between {low}–{high}.")
    return value


def read_image(raw):
    if not raw or len(raw) > 8 * 1024 * 1024:
        raise ValueError("Choose a JPEG or PNG photo up to 8 MB.")
    try:
        with Image.open(io.BytesIO(raw)) as original:
            if original.format not in ("JPEG", "PNG"):
                raise ValueError("Only JPEG and PNG images are supported.")
            if original.width * original.height > 24_000_000:
                raise ValueError("The image exceeds 24 megapixels.")
            if getattr(original, "is_animated", False):
                raise ValueError("Choose a still image. Animated images are unsupported.")
            image = ImageOps.exif_transpose(original).convert("RGB")
            image.thumbnail((1600, 1600))
            if min(image.size) < 160:
                raise ValueError("The image must be at least 160 pixels on each side.")
            return image
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError("Could not read the image. Choose a valid JPEG or PNG.")


def extract(image, *, allow_fallback=False):
    if not _lock.acquire(blocking=False):
        raise DetectorUnavailable("Another image is being processed. Try again shortly.")
    try:
        import mediapipe as mp

        with mp.solutions.pose.Pose(static_image_mode=True, model_complexity=1) as pose:
            result = pose.process(np.asarray(image))
    except Exception as exc:
        raise DetectorUnavailable(
            "MediaPipe could not start. Check the runtime and try again."
        ) from exc
    finally:
        _lock.release()
    if not result.pose_landmarks:
        raise ValueError("No body landmarks detected. Use a well-lit, front-facing full-body photo of one person.")
    return pose_features(result.pose_landmarks.landmark, image.size, allow_fallback=allow_fallback)


def pose_features(points, size, *, allow_fallback=False):
    def visible(index, margin=0.015):
        point = points[index]
        return (
            point.visibility >= 0.6
            and margin <= point.x <= 1 - margin
            and margin <= point.y <= 1 - margin
        )

    if not all(visible(index) for index in (0, 11, 12, 23, 24)):
        raise ValueError("Head, shoulder, or hip landmarks are unclear. Retake the photo facing the camera.")

    foot_indices = (29, 30, 31, 32)
    ankle_indices = (27, 28)
    source = "feet"
    if all(visible(index) for index in (*ankle_indices, *foot_indices)):
        lower_points = foot_indices
    elif allow_fallback:
        feet = [index for index in foot_indices if visible(index, margin=0)]
        ankles = [index for index in ankle_indices if visible(index, margin=0)]
        if feet and (not ankles or max(points[i].y for i in feet) >= max(points[i].y for i in ankles)):
            lower_points = feet
            source = "partial_feet"
        elif ankles:
            lower_points = ankles
            source = "ankles"
        else:
            raise ValueError("Feet or ankles are unclear. Use a photo with at least one leg fully visible.")
    else:
        raise ValueError("Your feet may be cropped or hidden. Retake a full-body photo.")

    w, h = size
    coords = [[round(p.x * w, 2), round(p.y * h, 2)] for p in points]
    # Pose has no crown landmark. Apparent span uses nose-to-lowest foot consistently.
    span = max(coords[i][1] for i in lower_points) - coords[0][1]
    min_span = max(120, h * 0.24) if allow_fallback else h * 0.35
    if span < min_span:
        raise ValueError("You are too far away. Move closer to the camera.")
    ratio = math.dist(coords[11], coords[12]) / span
    if not 0.08 <= ratio <= 0.5:
        raise ValueError("The pose or camera angle is unsuitable. Stand upright facing the camera.")
    return {
        "shoulder_ratio": ratio,
        "landmark_source": source,
        "landmarks": coords,
        "width": w,
        "height": h,
    }


def calibrated_height(points, reference_cm, width, height):
    if not isinstance(points, list) or len(points) != 4:
        raise ValueError("Mark both ends of the reference object, the top of your head, and the floor contact point.")
    parsed = []
    for p in points:
        if not isinstance(p, list) or len(p) != 2:
            raise ValueError("Invalid reference points.")
        parsed.append((number(p[0], 0, width, "X coordinate"), number(p[1], 0, height, "Y coordinate")))
    if parsed[0][1] >= parsed[1][1] or parsed[2][1] >= parsed[3][1]:
        raise ValueError("For both the reference object and your body, select the top before the bottom.")
    ref = math.dist(parsed[0], parsed[1])
    body = math.dist(parsed[2], parsed[3])
    if ref < 30 or body < 60:
        raise ValueError("The points are too close together. Mark them again.")
    return number(
        body / ref * number(reference_cm, 10, 250, "Reference object (cm)"), 120, 230, "Height (cm)"
    )


def height_from_reference(raw_points, point_space, reference_cm, size):
    if point_space not in (None, "pixels", "normalized"):
        raise ValueError("Invalid reference point coordinate space.")
    try:
        points = json.loads(raw_points)
    except json.JSONDecodeError:
        raise ValueError("Invalid reference points.") from None
    width, height = size
    if point_space == "normalized":
        if not isinstance(points, list) or len(points) != 4:
            raise ValueError("Mark all four reference points.")
        normalized = []
        for point in points:
            if not isinstance(point, list) or len(point) != 2:
                raise ValueError("Invalid reference points.")
            normalized.append([
                number(point[0], 0, 1, "X coordinate") * width,
                number(point[1], 0, 1, "Y coordinate") * height,
            ])
        points = normalized
    return calibrated_height(points, reference_cm, width, height)
