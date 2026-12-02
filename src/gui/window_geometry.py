"""Pixel geometry for a playback canvas and its enclosing window."""

type Size = tuple[int, int]
type Rect = tuple[int, int, int, int]


def fit_video_size(source: Size, available: Size) -> Size:
    width, height = source
    scale = min(1.0, available[0] / width, available[1] / height)
    return max(1, round(width * scale)), max(1, round(height * scale))


def lock_video_rect(rect: Rect, edge: int, source: Size, chrome: Size,
                    minimum: Size = (1, 1)) -> Rect:
    left, top, right, bottom = rect
    video_w, video_h = source
    extra_w, extra_h = chrome
    width, height = right - left - extra_w, bottom - top - extra_h

    if edge in (1, 2):  # WMSZ_LEFT, WMSZ_RIGHT
        scale = width / video_w
    elif edge in (3, 6):  # WMSZ_TOP, WMSZ_BOTTOM
        scale = height / video_h
    else:
        # Project a corner drag onto the video ratio so both axes influence it.
        scale = (width * video_w + height * video_h) / (video_w**2 + video_h**2)
    scale = max(scale, minimum[0] / video_w, minimum[1] / video_h)
    width, height = round(video_w * scale) + extra_w, round(video_h * scale) + extra_h

    if edge in (1, 4, 7):
        left = right - width
    else:
        right = left + width
    if edge in (3, 4, 5):
        top = bottom - height
    else:
        bottom = top + height
    return left, top, right, bottom
