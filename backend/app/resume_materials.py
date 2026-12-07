from __future__ import annotations

import re
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field

from .chunking import Block, blocks_from_text


class TextMaterial(BaseModel):
    name: str = Field(min_length=1, max_length=512)
    text: str = Field(max_length=16000)


class NewResumeRequest(BaseModel):
    experience: str = Field(default="", max_length=16000)
    files: list[TextMaterial] = Field(default_factory=list, max_length=8)
    github_url: str = Field(default="", max_length=512)


def github_blocks(url: str) -> list[Block]:
    parts = urlsplit(url)
    repository = parts.path.strip("/").removesuffix(".git")
    if (
        parts.scheme != "https"
        or parts.netloc.lower() != "github.com"
        or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repository)
        or repository.split("/")[1] in {".", ".."}
        or parts.query
        or parts.fragment
    ):
        raise ValueError("请输入 GitHub 公开仓库首页链接。")

    blocks = []
    with httpx.Client(
        base_url="https://api.github.com",
        headers={"Accept": "application/vnd.github.raw+json"},
        timeout=8,
    ) as client:
        for resource in ("readme", "contents/package.json", "contents/pyproject.toml", "contents/requirements.txt"):
            try:
                with client.stream("GET", f"/repos/{repository}/{resource}") as response:
                    if response.status_code == 404:
                        continue
                    response.raise_for_status()
                    content = bytearray()
                    for chunk in response.iter_bytes(chunk_size=4096):
                        content.extend(chunk)
                        if len(content) >= 12000:
                            break
            except httpx.HTTPError as exc:
                raise ValueError("无法读取 GitHub 公开仓库，请稍后重试。") from exc
            text = content[:12000].decode("utf-8", errors="ignore")
            blocks.extend(blocks_from_text(text, source=f"GitHub {repository}/{resource}"))
    if not blocks:
        raise ValueError("仓库没有可读取的 README 或项目配置，或仓库未公开。")
    return blocks


def material_blocks(data: NewResumeRequest) -> list[Block]:
    blocks = blocks_from_text(data.experience, source="个人经历")
    for file in data.files:
        if not file.name.lower().endswith((".txt", ".md")):
            raise ValueError("文件材料支持 .txt 和 .md。")
        blocks.extend(blocks_from_text(file.text, source=file.name))
    if data.github_url.strip():
        blocks.extend(github_blocks(data.github_url.strip()))
    if not blocks:
        raise ValueError("请至少填写或选择一份材料。")
    return blocks
