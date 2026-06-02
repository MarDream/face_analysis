"""
时序处理模块
对视频抽样结果进行时间域平滑、连续性确认和时间段生成。
"""
import logging
from dataclasses import dataclass
from typing import List

from app.config import settings

logger = logging.getLogger(__name__)


@dataclass
class FrameResult:
    """单帧识别结果。"""

    frame_index: int
    timestamp: float          # 采样中心时刻（秒）
    detected: bool            # 是否检测到目标人脸
    similarity: float = 0.0   # 相似度
    sample_start: float | None = None  # 该样本代表的起始时间（秒）
    sample_end: float | None = None    # 该样本代表的结束时间（秒）

    @property
    def start(self) -> float:
        return self.sample_start if self.sample_start is not None else self.timestamp

    @property
    def end(self) -> float:
        return self.sample_end if self.sample_end is not None else self.timestamp

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class TimeSegment:
    """时间段。"""

    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


def _clone_frame_result(
    result: FrameResult,
    detected: bool | None = None,
) -> FrameResult:
    """复制帧结果并允许覆盖 detected 标记。"""
    return FrameResult(
        frame_index=result.frame_index,
        timestamp=result.timestamp,
        detected=result.detected if detected is None else detected,
        similarity=result.similarity,
        sample_start=result.start,
        sample_end=result.end,
    )


def _estimate_typical_interval(results: List[FrameResult], duration: float = 0.0) -> float:
    """估计时间线上典型采样间隔。"""
    if not results:
        return 0.0

    if len(results) == 1:
        if duration > 0:
            return duration
        return max(results[0].duration, settings.MIN_SEGMENT_DURATION)

    timestamps = sorted(r.timestamp for r in results)
    diffs = [
        max(0.0, timestamps[i] - timestamps[i - 1])
        for i in range(1, len(timestamps))
    ]
    positive_diffs = [d for d in diffs if d > 1e-6]
    if not positive_diffs:
        return max(results[0].duration, settings.MIN_SEGMENT_DURATION)

    positive_diffs.sort()
    mid = len(positive_diffs) // 2
    if len(positive_diffs) % 2 == 1:
        return positive_diffs[mid]
    return (positive_diffs[mid - 1] + positive_diffs[mid]) / 2.0


def _attach_sample_spans(
    frame_results: List[FrameResult],
    duration: float,
) -> List[FrameResult]:
    """
    为每个采样点分配代表的时间区间。

    使用相邻采样点中点划分样本边界，保证在不规则抽帧时，
    每个采样结果代表一段真实时间而不是单个时间点。
    """
    if not frame_results:
        return []

    sorted_results = sorted(frame_results, key=lambda r: r.timestamp)
    n = len(sorted_results)
    attached: List[FrameResult] = []

    for idx, result in enumerate(sorted_results):
        prev_ts = sorted_results[idx - 1].timestamp if idx > 0 else 0.0
        next_ts = sorted_results[idx + 1].timestamp if idx < n - 1 else duration

        if n == 1:
            start = 0.0
            end = duration if duration > 0 else result.timestamp
        else:
            start = 0.0 if idx == 0 else (prev_ts + result.timestamp) * 0.5
            end = duration if idx == n - 1 and duration > 0 else (result.timestamp + next_ts) * 0.5

        if duration > 0:
            start = max(0.0, min(start, duration))
            end = max(start, min(end, duration))
        else:
            start = max(0.0, start)
            end = max(start, end)

        attached.append(
            FrameResult(
                frame_index=result.frame_index,
                timestamp=result.timestamp,
                detected=result.detected,
                similarity=result.similarity,
                sample_start=start,
                sample_end=end,
            )
        )

    return attached


def _compute_overlap(start1: float, end1: float, start2: float, end2: float) -> float:
    """计算两个时间区间的重叠长度。"""
    return max(0.0, min(end1, end2) - max(start1, start2))


def temporal_smoothing(
    frame_results: List[FrameResult],
    fps: float = 1.0,
    min_duration: float = 0.0,
) -> List[TimeSegment]:
    """
    将按时间排序的检测结果转换为连续时间段。

    注意：这里按样本覆盖区间而不是采样时间点生成段。
    """
    if not frame_results:
        return []

    if min_duration <= 0.0:
        min_duration = settings.MIN_SEGMENT_DURATION

    sorted_results = sorted(frame_results, key=lambda r: (r.start, r.end))
    segments: List[TimeSegment] = []
    current_start: float | None = None
    current_end: float | None = None

    for result in sorted_results:
        if result.detected:
            if current_start is None:
                current_start = result.start
                current_end = result.end
            else:
                current_end = max(current_end or result.end, result.end)
        elif current_start is not None and current_end is not None:
            segments.append(TimeSegment(start=current_start, end=current_end))
            current_start = None
            current_end = None

    if current_start is not None and current_end is not None:
        segments.append(TimeSegment(start=current_start, end=current_end))

    filtered = [seg for seg in segments if seg.duration >= min_duration]

    logger.debug(
        "时序平滑: %d 样本 → %d 段（过滤前 %d 段，min_duration=%.2f）",
        len(frame_results),
        len(filtered),
        len(segments),
        min_duration,
    )
    return filtered


def multi_frame_voting(
    results: List[FrameResult],
    window_size: int = 0,
    vote_threshold: float = 0.0,
    window_duration: float | None = None,
    total_duration: float = 0.0,
) -> List[FrameResult]:
    """
    时间域多帧投票。

    在中心时刻附近的时间窗口内，按各样本覆盖时长加权投票。
    """
    if not results:
        return []

    if vote_threshold <= 0.0:
        vote_threshold = settings.VOTE_THRESHOLD

    sorted_results = sorted(results, key=lambda r: r.timestamp)
    typical_interval = _estimate_typical_interval(sorted_results, total_duration)
    if window_duration is None or window_duration <= 0.0:
        if window_size <= 0:
            window_size = settings.VOTE_WINDOW_SIZE
        window_duration = max(
            typical_interval,
            float(window_size) * max(typical_interval, 1e-3),
        )

    half_window = window_duration * 0.5
    voted: List[FrameResult] = []

    for current in sorted_results:
        window_start = max(0.0, current.timestamp - half_window)
        window_end = current.timestamp + half_window
        if total_duration > 0:
            window_end = min(total_duration, window_end)

        positive_weight = 0.0
        total_weight = 0.0

        for candidate in sorted_results:
            overlap = _compute_overlap(
                window_start,
                window_end,
                candidate.start,
                candidate.end,
            )
            if overlap <= 0.0:
                continue
            total_weight += overlap
            if candidate.detected:
                positive_weight += overlap

        ratio = (positive_weight / total_weight) if total_weight > 1e-6 else (1.0 if current.detected else 0.0)
        voted.append(_clone_frame_result(current, detected=ratio >= vote_threshold))

    true_before = sum(1 for r in results if r.detected)
    true_after = sum(1 for r in voted if r.detected)
    logger.debug(
        "时间域投票: window_duration=%.2f, threshold=%.2f, True样本 %d → %d",
        window_duration,
        vote_threshold,
        true_before,
        true_after,
    )
    return voted


def continuous_frame_confirmation(
    results: List[FrameResult],
    max_gap: float = 0.0,
    threshold: int = 0,
    min_duration: float | None = None,
    total_duration: float = 0.0,
) -> List[FrameResult]:
    """
    时间域连续确认。

    只有在 detected=True 的连续时间块持续达到最小时长时，才保留为有效出现。
    """
    if not results:
        return []

    if max_gap <= 0.0:
        max_gap = settings.MAX_GAP_DURATION

    sorted_results = sorted(results, key=lambda r: (r.start, r.end))
    typical_interval = _estimate_typical_interval(sorted_results, total_duration)

    if min_duration is None or min_duration <= 0.0:
        if threshold <= 0:
            threshold = settings.CONFIRM_THRESHOLD
        min_duration = max(
            typical_interval,
            float(threshold) * max(typical_interval, 1e-3),
        )

    blocks: List[List[FrameResult]] = []
    current_block: List[FrameResult] = []

    for result in sorted_results:
        if result.detected:
            if current_block:
                gap = result.start - current_block[-1].end
                if gap > max_gap:
                    blocks.append(current_block)
                    current_block = [result]
                else:
                    current_block.append(result)
            else:
                current_block = [result]
        elif current_block:
            blocks.append(current_block)
            current_block = []

    if current_block:
        blocks.append(current_block)

    confirmed_indexes: set[int] = set()
    for block in blocks:
        block_duration = max(0.0, block[-1].end - block[0].start)
        if block_duration + 1e-6 >= min_duration:
            for result in block:
                confirmed_indexes.add(result.frame_index)

    confirmed = [
        _clone_frame_result(
            result,
            detected=result.frame_index in confirmed_indexes,
        )
        for result in sorted_results
    ]

    logger.debug(
        "时间域连续确认: max_gap=%.2f, min_duration=%.2f, %d 块 → %d 样本确认",
        max_gap,
        min_duration,
        len(blocks),
        len(confirmed_indexes),
    )
    return confirmed


def merge_adjacent_segments(
    segments: List[TimeSegment],
    max_gap: float = 0.0,
) -> List[TimeSegment]:
    """合并间隔不超过 max_gap 的相邻时间段。"""
    if not segments:
        return []

    if max_gap <= 0.0:
        max_gap = settings.MAX_GAP_DURATION

    sorted_segs = sorted(segments, key=lambda s: s.start)
    merged: List[TimeSegment] = [TimeSegment(start=sorted_segs[0].start, end=sorted_segs[0].end)]

    for seg in sorted_segs[1:]:
        last = merged[-1]
        gap = seg.start - last.end
        if gap <= max_gap:
            merged[-1] = TimeSegment(start=last.start, end=max(last.end, seg.end))
        else:
            merged.append(TimeSegment(start=seg.start, end=seg.end))

    if len(merged) < len(sorted_segs):
        logger.debug(
            "段合并: %d → %d 段 (max_gap=%.2f)",
            len(sorted_segs),
            len(merged),
            max_gap,
        )
    return merged


def smooth_segments(
    timeline: list[tuple[float, bool]],
    duration: float,
    vote_window: int = 5,
    vote_threshold: float = 0.6,
    max_gap: float = 0.3,
    confirm_threshold: int = 3,
    min_segment: float = 0.5,
    segment_merge_gap: float = None,
    vote_window_seconds: float | None = None,
    confirm_min_duration: float | None = None,
) -> tuple[list[dict], list[dict]]:
    """
    综合时序处理：时间域投票 + 时间域连续确认 + 段平滑 + 段合并。
    """
    if not timeline:
        return [], []

    if segment_merge_gap is None:
        segment_merge_gap = max_gap

    frame_results = [
        FrameResult(
            frame_index=i,
            timestamp=ts,
            detected=detected,
            similarity=0.0,
        )
        for i, (ts, detected) in enumerate(timeline)
    ]
    frame_results = _attach_sample_spans(frame_results, duration)

    if vote_window_seconds is None or vote_window_seconds <= 0.0:
        vote_window_seconds = settings.VOTE_WINDOW_DURATION
    if confirm_min_duration is None or confirm_min_duration <= 0.0:
        confirm_min_duration = settings.CONFIRM_MIN_DURATION

    voted = multi_frame_voting(
        frame_results,
        window_size=vote_window,
        vote_threshold=vote_threshold,
        window_duration=vote_window_seconds,
        total_duration=duration,
    )

    confirmed = continuous_frame_confirmation(
        voted,
        max_gap=max_gap,
        threshold=confirm_threshold,
        min_duration=confirm_min_duration,
        total_duration=duration,
    )

    smoothed = temporal_smoothing(
        confirmed,
        fps=1.0,
        min_duration=min_segment,
    )

    merged = merge_adjacent_segments(smoothed, max_gap=segment_merge_gap)

    present_segments = [
        {"start": round(s.start, 2), "end": round(s.end, 2)}
        for s in merged
    ]

    absent_segments: list[dict] = []
    if duration > 0:
        current_time = 0.0
        for seg in merged:
            if seg.start > current_time:
                absent_segments.append(
                    {
                        "start": round(current_time, 2),
                        "end": round(seg.start, 2),
                    }
                )
            current_time = max(current_time, seg.end)
        if current_time < duration:
            absent_segments.append(
                {
                    "start": round(current_time, 2),
                    "end": round(duration, 2),
                }
            )

    return present_segments, absent_segments
