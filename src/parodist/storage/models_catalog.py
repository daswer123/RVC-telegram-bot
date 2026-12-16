from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXTS = {".mp3", ".ogg", ".wav", ".flac", ".m4a"}


@dataclass(frozen=True)
class CharacterModel:
    id: str  # "Category/FolderName"
    category: str
    name: str
    description: str
    gender: str  # male | female | child | unknown
    pth_path: Path
    index_path: Path | None
    image_path: Path | None
    sample_path: Path | None


class ModelsCatalog:
    """Auto-discovering catalog of RVC voice models with hot-reload and search."""

    def __init__(self, models_dir: Path) -> None:
        self._models_dir = models_dir
        self._categories: dict[str, list[CharacterModel]] = {}
        self._by_id: dict[str, CharacterModel] = {}
        self.reload()

    @property
    def default_image(self) -> Path | None:
        for ext in (".png", ".jpg", ".jpeg"):
            candidate = self._models_dir / f"default{ext}"
            if candidate.is_file():
                return candidate
        return None

    def reload(self) -> int:
        """Rescan MODELS/ directory without restarting the bot. Returns total model count."""
        categories: dict[str, list[CharacterModel]] = {}
        by_id: dict[str, CharacterModel] = {}

        if not self._models_dir.exists():
            self._categories = {}
            self._by_id = {}
            return 0

        for cat_dir in sorted(self._models_dir.iterdir()):
            if not cat_dir.is_dir() or cat_dir.name.startswith(".") or cat_dir.name == "imgs":
                continue

            # Support both MODELS/<Category>/<Character>/*.pth and MODELS/<Character>/*.pth
            direct_pth = self._find_first(cat_dir, {".pth"})
            if direct_pth is not None:
                model = self._parse_character_dir("Общие", cat_dir, direct_pth)
                categories.setdefault("Общие", []).append(model)
                by_id[model.id] = model
                continue

            for char_dir in sorted(cat_dir.iterdir()):
                if not char_dir.is_dir() or char_dir.name.startswith("."):
                    continue
                pth_file = self._find_first(char_dir, {".pth"})
                if pth_file is None:
                    continue
                model = self._parse_character_dir(cat_dir.name, char_dir, pth_file)
                categories.setdefault(cat_dir.name, []).append(model)
                by_id[model.id] = model

        for items in categories.values():
            items.sort(key=lambda m: m.name.lower())

        self._categories = dict(sorted(categories.items(), key=lambda kv: kv[0].lower()))
        self._by_id = by_id
        return len(by_id)

    def _parse_character_dir(
        self, category: str, char_dir: Path, pth_file: Path
    ) -> CharacterModel:
        index_file = self._find_first(char_dir, {".index"})
        image_file = self._find_first(char_dir, IMAGE_EXTS) or self.default_image
        sample_file = self._find_first(char_dir, AUDIO_EXTS)
        txt_file = self._find_first(char_dir, {".txt"})

        name = char_dir.name
        description = ""
        gender = "unknown"

        if txt_file is not None:
            try:
                lines = [
                    line.strip()
                    for line in txt_file.read_text(encoding="utf-8", errors="replace").splitlines()
                    if line.strip()
                ]
                if len(lines) >= 1:
                    name = lines[0]
                if len(lines) >= 2:
                    description = lines[1]
                if len(lines) >= 3 and lines[2].lower() in {"male", "female", "child"}:
                    gender = lines[2].lower()
            except Exception:
                pass

        char_id = f"{category}/{char_dir.name}"
        return CharacterModel(
            id=char_id,
            category=category,
            name=name,
            description=description,
            gender=gender,
            pth_path=pth_file,
            index_path=index_file,
            image_path=image_file,
            sample_path=sample_file,
        )

    @staticmethod
    def _find_first(folder: Path, extensions: set[str]) -> Path | None:
        for p in sorted(folder.iterdir()):
            if p.is_file() and p.suffix.lower() in extensions:
                return p
        return None

    @property
    def total_count(self) -> int:
        return len(self._by_id)

    def list_categories(self) -> list[str]:
        return list(self._categories.keys())

    def list_in_category(self, category: str) -> list[CharacterModel]:
        return self._categories.get(category, [])

    def get(self, char_id: str | None) -> CharacterModel | None:
        if not char_id:
            return None
        return self._by_id.get(char_id)

    def first(self) -> CharacterModel | None:
        for items in self._categories.values():
            if items:
                return items[0]
        return None

    def search(self, query: str, limit: int = 20) -> list[CharacterModel]:
        q = query.strip().lower()
        if not q:
            return []
        matches: list[tuple[int, CharacterModel]] = []
        for model in self._by_id.values():
            name_l = model.name.lower()
            desc_l = model.description.lower()
            cat_l = model.category.lower()
            if name_l == q:
                score = 0
            elif name_l.startswith(q):
                score = 1
            elif q in name_l:
                score = 2
            elif q in desc_l or q in cat_l:
                score = 3
            else:
                continue
            matches.append((score, model))
        matches.sort(key=lambda item: (item[0], item[1].name.lower()))
        return [m for _, m in matches[:limit]]
