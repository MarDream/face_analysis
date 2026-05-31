"""
时序处理模块
对视频帧序列的识别结果进行时序平滑、多帧投票、连续帧确认和段合并
"""
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

import numpy as np

from app.config import settings

logger = logging.getLogger(__name__)


@dataclass
class FrameResult:
    """单帧识别结果"""
    frame_index: int
    timestamp: float          # 秒
    detected: bool            # 是否检测到目标人脸
    similarity: float = 0.0   # 相似度


@dataclass
class TimeSegment:
    """时间段"""
    start: float    # 开始时间（秒）
    end: float      # 结束时间（秒）

    @property
    def duration(self) -> float:
        return self.end - self.start


def temporal_smoothing(
    frame_results: List[FrameResult],
    fps: float = 1.0,
    min_duration: float = 0.0,
) -> List[TimeSegment]:
    """
    时序平滑：将帧级检测结果转为连续时间段

    将连续检测到目标的帧合并为时间段，并过滤掉短于 min_duration 的段。

    Args:
        frame_results: 按时间排序的帧结果列表
        fps: 帧率（用于计算时间戳，当 FrameResult 已含 timestamp 时可传 1.0）
        min_duration: 最小段持续时间（秒），低于此值的段会被丢弃

    Returns:
        平滑后的时间段列表
    """
    if not frame_results:
        return []

    if min_duration <= 0.0:
        min_duration = settings.MIN_SEGMENT_DURATION

    # 按时间戳排序
    sorted_results = sorted(frame_results, key=lambda r: r.timestamp)

    segments: List[TimeSegment] = []
    current_start: float = 0.0
    last_timestamp: float = 0.0  # 记录上一检测帧的时间，用于精确段结束
    in_segment = False

    for result in sorted_results:
        if result.detected:
            if not in_segment:
                current_start = result.timestamp
                in_segment = True
        else:
            if in_segment:
                segments.append(TimeSegment(start=current_start, end=last_timestamp))
                in_segment = False
        last_timestamp = result.timestamp

    # 关闭最后一个段
    if in_segment:
        segments.append(TimeSegment(start=current_start, end=last_timestamp))

    # 过滤短段
    filtered = [seg for seg in segments if seg.duration >= min_duration]

    logger.debug(
        "时序平滑: %d 帧 → %d 段（过滤前 %d 段，min_duration=%.2f）",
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
) -> List[FrameResult]:
    """
    多帧投票：在滑动窗口内对帧结果进行投票平滑

    如果窗口内检测为 True 的比例超过 vote_threshold，则将窗口中心帧标记为 True。

    Args:
        results: 按时间排序的帧结果列表
        window_size: 投票窗口大小（奇数）；默认使用配置值
        vote_threshold: 投票阈值（0-1）；默认使用配置值

    Returns:
        投票平滑后的帧结果列表
    """
    if not results:
        return []

    if window_size <= 0:
        window_size = settings.VOTE_WINDOW_SIZE
    # 确保窗口大小为奇数
    if window_size % 2 == 0:
        window_size += 1

    if vote_threshold <= 0.0:
        vote_threshold = settings.VOTE_THRESHOLD

    sorted_results = sorted(results, key=lambda r: r.frame_index)
    n = len(sorted_results)
    half_w = window_size // 2

    voted: List[FrameResult] = []

    for i in range(n):
        window_start = max(0, i - half_w)
        window_end = min(n, i + half_w + 1)

        window = sorted_results[window_start:window_end]
        positive_count = sum(1 for r in window if r.detected)
        ratio = positive_count / len(window)

        voted.append(
            FrameResult(
                frame_index=sorted_results[i].frame_index,
                timestamp=sorted_results[i].timestamp,
                detected=ratio >= vote_threshold,
                similarity=sorted_results[i].similarity,
            )
        )

    true_before = sum(1 for r in results if r.detected)
    true_after = sum(1 for r in voted if r.detected)
    logger.debug(
        "多帧投票: window=%d, threshold=%.2f, True帧 %d → %d",
        window_size,
        vote_threshold,
        true_before,
        true_after,
    )
    return voted


def continuous_frame_confirmation(
    results: List[FrameResult],
    max_gap: float = 0.0,
    threshold: int = 0,
) -> List[FrameResult]:
    """
    连续帧确认：要求至少连续 threshold 帧检测到目标才确认为有效出现

    策略：
    1. 将结果按时间戳分组为连续的 detected=True 块
    2. 检测块中帧间距不超过 max_gap
    3. 只有帧数 >= threshold 的块中帧才保持 detected=True
    4. 其余帧标记为 detected=False

    Args:
        results: 帧结果列表
        max_gap: 帧之间最大允许时间间隔（秒）；默认使用配置值
        threshold: 最少连续帧数；默认使用配置值

    Returns:
        连续帧确认后的帧结果列表
    """
    if not results:
        return []

    if max_gap <= 0.0:
        max_gap = settings.MAX_GAP_DURATION
    if threshold <= 0:
        threshold = settings.CONFIRM_THRESHOLD

    sorted_results = sorted(results, key=lambda r: r.timestamp)

    # 找出 detected=True 的连续块（按时间间隔切分）
    blocks: List[List[FrameResult]] = []
    current_block: List[FrameResult] = []

    for result in sorted_results:
        if result.detected:
            if current_block:
                gap = result.timestamp - current_block[-1].timestamp
                if gap > max_gap:
                    # 新块
                    blocks.append(current_block)
                    current_block = [result]
                else:
                    current_block.append(result)
            else:
                current_block = [result]
        else:
            if current_block:
                blocks.append(current_block)
                current_block = []

    if current_block:
        blocks.append(current_block)

    # 过滤：只保留帧数 >= threshold 的块
    confirmed_set: set = set()
    for block in blocks:
        if len(block) >= threshold:
            for r in block:
                confirmed_set.add(r.frame_index)

    confirmed: List[FrameResult] = []
    for result in sorted_results:
        confirmed.append(
            FrameResult(
                frame_index=result.frame_index,
                timestamp=result.timestamp,
                detected=result.frame_index in confirmed_set,
                similarity=result.similarity,
            )
        )

    logger.debug(
        "连续帧确认: max_gap=%.2f, threshold=%d, %d 块 → %d 帧确认",
        max_gap,
        threshold,
        len(blocks),
        len(confirmed_set),
    )
    return confirmed


def merge_adjacent_segments(
    segments: List[TimeSegment],
    max_gap: float = 0.0,
) -> List[TimeSegment]:
    """
    合并相邻时间段

    如果两个段之间的间隔小于等于 max_gap，则合并为一个段。

    Args:
        segments: 时间段列表
        max_gap: 最大合并间隔（秒）；默认使用配置值

    Returns:
        合并后的时间段列表
    """
    if not segments:
        return []

    if max_gap <= 0.0:
        max_gap = settings.MAX_GAP_DURATION

    # 按开始时间排序
    sorted_segs = sorted(segments, key=lambda s: s.start)

    merged: List[TimeSegment] = [TimeSegment(start=sorted_segs[0].start, end=sorted_segs[0].end)]

    for seg in sorted_segs[1:]:
        last = merged[-1]
        gap = seg.start - last.end

        if gap <= max_gap:
            # 合并：扩展结束时间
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
) -> tuple[list[dict], list[dict]]:
    """
    综合时序处理：多帧投票 + 连续帧确认 + 时序平滑 + 段合并

    将帧级 (timestamp, detected) 列表转换为出现时间段和缺席时间段。

    Args:
        timeline: [(timestamp, detected), ...] 帧级检测结果
        duration: 视频总时长（秒）
        vote_window: 投票窗口大小
        vote_threshold: 投票阈值
        max_gap: 最大允许间隔（秒），用于连续帧确认
        confirm_threshold: 连续帧确认阈值
        min_segment: 最小段持续时间（秒）
        segment_merge_gap: 段合并间隔（���），用于合并相邻时间段。
                           如果为 None，则使用 max_gap 的值（向后兼容）。
                           独立设置可实现更宽松的段合并（如 1~1.5 ���）

    Returns:
        (present_segments, absent_segments) 两个时间段列表
    """
    if not timeline:
        return [], []

    # 如果未指定段合并间隔，使用 max_gap（向后兼容）
    if segment_merge_gap is None:
        segment_merge_gap = max_gap

    # 将 timeline 转换为 FrameResult 列表
    frame_results = [
        FrameResult(
            frame_index=i,
            timestamp=ts,
            detected=detected,
            similarity=0.0,
        )
        for i, (ts, detected) in enumerate(timeline)
    ]

    # 1. 多帧投票
    voted = multi_frame_voting(
        frame_results,
        window_size=vote_window,
        vote_threshold=vote_threshold,
    )

    # 2. 连续帧确认
    confirmed = continuous_frame_confirmation(
        voted,
        max_gap=max_gap,
        threshold=confirm_threshold,
    )

    # 3. 时序平滑
    smoothed = temporal_smoothing(
        confirmed,
        fps=1.0,
        min_duration=min_segment,
    )

    # 4. 合并相邻段（使用��立的 segment_merge_gap 参数）
    merged = merge_adjacent_segments(smoothed, max_gap=segment_merge_gap)

    # 转换为 dict 列表
    present_segments = [
        {"start": round(s.start, 2), "end": round(s.end, 2)}
        for s in merged
    ]

    # 计算缺席时间段
    absent_segments = []
    if duration > 0:
        current_time = 0.0
        for seg in merged:
            if seg.start > current_time:
                absent_segments.append({
                    "start": round(current_time, 2),
                    "end": round(seg.start, 2),
                })
            current_time = seg.end
        if current_time < duration:
            absent_segments.append({
                "start": round(current_time, 2),
                "end": round(duration, 2),
            })

    return present_segments, absent_segments
