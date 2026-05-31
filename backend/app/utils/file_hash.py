"""
文件去重工具模块
通过计算文件哈希值实现去重，避免存储重复文件
"""
import hashlib
import os
from typing import Optional


def calculate_file_hash(file_path: str, algorithm: str = "sha256", chunk_size: int = 8192) -> str:
    """
    计算文件的哈希值（支持大文件流式计算）

    Args:
        file_path: 文件路径
        algorithm: 哈希算法，支持 md5/sha1/sha256/sha512
        chunk_size: 每次读取的块大小（字节）

    Returns:
        十六进制哈希字符串
    """
    if algorithm == "md5":
        hasher = hashlib.md5()
    elif algorithm == "sha1":
        hasher = hashlib.sha1()
    elif algorithm == "sha256":
        hasher = hashlib.sha256()
    elif algorithm == "sha512":
        hasher = hashlib.sha512()
    else:
        raise ValueError(f"不支持的哈希算法: {algorithm}")

    with open(file_path, "rb") as f:
        while chunk := f.read(chunk_size):
            hasher.update(chunk)

    return hasher.hexdigest()


def calculate_bytes_hash(data: bytes, algorithm: str = "sha256") -> str:
    """
    计算字节数据的哈希值

    Args:
        data: 字节数据
        algorithm: 哈希算法

    Returns:
        十六进制哈希字符串
    """
    if algorithm == "md5":
        hasher = hashlib.md5()
    elif algorithm == "sha1":
        hasher = hashlib.sha1()
    elif algorithm == "sha256":
        hasher = hashlib.sha256()
    elif algorithm == "sha512":
        hasher = hashlib.sha512()
    else:
        raise ValueError(f"不支持的哈希算法: {algorithm}")

    hasher.update(data)
    return hasher.hexdigest()


def get_file_extension(filename: str) -> str:
    """获取文件扩展名（包含点号）"""
    ext = os.path.splitext(filename)[1].lower()
    return ext if ext else ".bin"