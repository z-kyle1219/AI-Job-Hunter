from __future__ import annotations

import re
from pathlib import PurePosixPath
from urllib.parse import quote, urlsplit

import httpx
from pydantic import BaseModel, Field

from .chunking import Block, blocks_from_text, estimate_tokens

CODE_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".kt", ".swift", ".vue", ".cs", ".rb", ".cpp", ".c"}
SKIP_DIRECTORIES = {"node_modules", "vendor", "dist", "build", "generated", "fixtures", "migrations"}


GITHUB_TOKEN_BUDGET = 9000
REPOSITORY_TOKEN_BUDGET = 3000
ENTRYPOINTS = {"main", "app", "index", "__main__"}


def source_paths(tree: list[dict]) -> list[PurePosixPath]:
    paths = []
    for entry in tree:
        path = PurePosixPath(entry["path"])
        if (
            entry.get("type") != "blob"
            or entry.get("mode") not in {"100644", "100755"}
            or path.suffix.lower() not in CODE_SUFFIXES
            or not 0 < entry.get("size", 0) <= 30000
            or any(part.startswith(".") or part.lower() in SKIP_DIRECTORIES for part in path.parts)
            or any(word in path.name.lower() for word in (".min.", ".generated.", "secret", "credential"))
        ):
            continue
        paths.append(path)
    return sorted(paths, key=lambda path: (len(path.parts), str(path)))


def path_terms(path: PurePosixPath) -> set[str]:
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", path.stem)
    return set(re.findall(r"[a-z][a-z0-9]{2,}", name.lower())) - {
        "test", "spec", "main", "app", "index", "init", "config", "settings",
    }


def is_test(path: PurePosixPath) -> bool:
    return bool({"test", "tests", "__tests__"} & set(path.parts)) or bool(
        re.search(r"(?:^|[_.-])(?:test|spec)(?:$|[_.-])", path.stem.lower())
    )


def referenced_paths(text: str, origin: PurePosixPath, candidates: list[PurePosixPath]) -> list[PurePosixPath]:
    imports = [
        line for line in text.splitlines()
        if re.search(r"\b(?:import|from|require|include|use)\b", line)
    ]
    names = re.findall(r"[\w-]+", "\n".join(imports))
    return sorted(
        (path for path in candidates if path != origin and path.stem in names),
        key=lambda path: (path.parent != origin.parent, len(path.parts), str(path)),
    )


def read_resource(client: httpx.Client, repository: str, resource: str) -> str:
    with client.stream("GET", f"/repos/{repository}/{resource}") as response:
        if response.status_code == 404:
            return ""
        response.raise_for_status()
        content = bytearray()
        for chunk in response.iter_bytes(chunk_size=4096):
            content.extend(chunk)
            if len(content) >= 30000:
                break
    return content[:30000].decode("utf-8", errors="ignore")


def evidence_excerpt(text: str, terms: set[str], budget: int) -> str:
    lines = text.splitlines()
    windows = [(index, lines[index:index + 20]) for index in range(0, len(lines), 20)]
    ranked = sorted(windows, key=lambda item: (
        -sum(bool(terms & set(re.findall(r"[a-z][a-z0-9]{2,}", line.lower().replace("_", " ")))) for line in item[1]),
        item[0],
    ))
    excerpts = []
    for index, window in ranked:
        while window:
            excerpt = f"L{index + 1}-L{index + len(window)}\n" + "\n".join(window)
            if estimate_tokens(excerpt) + 2 <= budget:
                break
            window = window[:-1]
        if not window:
            continue
        excerpts.append((index, excerpt))
        budget -= estimate_tokens(excerpt) + 2
    return "\n\n".join(excerpt for _, excerpt in sorted(excerpts))


class TextMaterial(BaseModel):
    name: str = Field(min_length=1, max_length=512)
    text: str = Field(max_length=16000)


class NewResumeRequest(BaseModel):
    experience: str = Field(default="", max_length=16000)
    files: list[TextMaterial] = Field(default_factory=list, max_length=8)
    github_url: str = Field(default="", max_length=512)
    github_urls: list[str] = Field(default_factory=list, max_length=6)
    source_resume_id: str | None = Field(default=None, max_length=36)


def github_blocks(url: str, *, budget: int = REPOSITORY_TOKEN_BUDGET) -> list[Block]:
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
        try:
            tree = client.get(
                f"/repos/{repository}/git/trees/HEAD",
                params={"recursive": "1"},
                headers={"Accept": "application/vnd.github+json"},
            )
            tree.raise_for_status()
            paths = source_paths(tree.json()["tree"])
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise ValueError("无法读取 GitHub 仓库目录，请确认仓库公开并稍后重试。") from exc

        def add_evidence(resource: str, excerpt: str) -> None:
            nonlocal budget
            source = f"GitHub {repository}/{resource}"
            cost = estimate_tokens(excerpt) + estimate_tokens(source) + 24
            if excerpt.strip() and cost <= budget:
                blocks.append(Block("", source, "evidence", excerpt, len(blocks)))
                budget -= cost

        try:
            readme = read_resource(client, repository, "readme")
            add_evidence("readme", readme[: min(1200, budget // 4)])
            readme_terms = set(re.findall(r"[a-z][a-z0-9]{2,}", readme.lower()))
            code = [path for path in paths if not is_test(path)]
            entry = next((path for path in code if path.stem.lower() in ENTRYPOINTS), None)
            features = sorted(code, key=lambda path: -len(path_terms(path) & readme_terms))
            seeds = list(dict.fromkeys(path for path in [*features[:2], entry] if path))
            pending = seeds.copy()
            visited = set()
            implementation_terms = set()
            # Reserve room for a test that exercises one of the selected modules.
            for _ in range(6):
                if not pending or budget < 450:
                    break
                path = pending.pop(0)
                visited.add(path)
                resource = f"contents/{quote(str(path), safe='/')}"
                text = read_resource(client, repository, resource)
                terms = path_terms(path) | implementation_terms
                excerpt = evidence_excerpt(text, terms, min(450, budget - 250))
                add_evidence(str(path), excerpt)
                if excerpt:
                    implementation_terms.update(path_terms(path))
                dependencies = referenced_paths(text, path, code)
                unvisited_seeds = [item for item in pending if item in seeds]
                pending = list(dict.fromkeys(
                    item for item in [*unvisited_seeds, *dependencies, *pending] if item not in visited
                ))
            tests = [path for path in paths if is_test(path)]
            related = max(tests, key=lambda path: len(path_terms(path) & implementation_terms), default=None)
            if related and path_terms(related) & implementation_terms and budget >= 150:
                text = read_resource(client, repository, f"contents/{quote(str(related), safe='/')}")
                add_evidence(str(related), evidence_excerpt(text, implementation_terms, min(400, budget - 100)))
            for name in ("package.json", "pyproject.toml", "requirements.txt"):
                if budget < 150:
                    break
                text = read_resource(client, repository, f"contents/{name}")
                add_evidence(name, text[: min(400, budget - 100)])
        except httpx.HTTPError as exc:
            raise ValueError("无法读取 GitHub 公开仓库，请稍后重试。") from exc
    if not blocks:
        raise ValueError("仓库没有可读取的 README、项目配置或源码。")
    return blocks


def material_blocks(data: NewResumeRequest) -> list[Block]:
    blocks = blocks_from_text(data.experience, source="个人经历")
    for file in data.files:
        if not file.name.lower().endswith((".txt", ".md")):
            raise ValueError("文件材料支持 .txt 和 .md。")
        blocks.extend(blocks_from_text(file.text, source=file.name))
    urls = list(dict.fromkeys(url.strip() for url in [data.github_url, *data.github_urls] if url.strip()))
    for url in urls:
        try:
            blocks.extend(github_blocks(url, budget=min(REPOSITORY_TOKEN_BUDGET, GITHUB_TOKEN_BUDGET // len(urls))))
        except ValueError as exc:
            raise ValueError(f"{url}: {exc}") from exc
    return blocks
