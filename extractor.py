"""Modern Phigros APK / XAPK / APKS chart extractor powered by UnityPy."""

from io import BytesIO
import json
from pathlib import Path
from typing import Callable, Optional
import zipfile

from catalog import Catalog


def _open_inner_apk(path: Path) -> zipfile.ZipFile:
    """Opens a standard .apk or locates the asset-bearing APK inside a .xapk/.apks bundle."""
    zf = zipfile.ZipFile(path, "r")
    names = zf.namelist()
    if any(n.startswith("assets/aa/") for n in names):
        return zf

    # Handle split bundles (.xapk / .apks) containing base.apk or asset pack APKs
    for name in names:
        if name.endswith(".apk"):
            raw = zf.read(name)
            inner = zipfile.ZipFile(BytesIO(raw), "r")
            if any(n.startswith("assets/aa/") for n in inner.namelist()):
                zf.close()
                return inner
            inner.close()

    zf.close()
    raise RuntimeError(
        "Could not find 'assets/aa/' inside the archive. "
        "Please select a full Phigros .apk, .apks, or .xapk package."
    )


def extract_apk(
    apk_path: str | Path,
    output_root: str | Path = ".",
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> int:
    """Extracts Phigros chart JSON files from an APK into ./Assets/Tracks/.

    Returns the number of chart files extracted.
    """
    try:
        import UnityPy
    except ImportError as exc:
        raise RuntimeError(
            "UnityPy is required for APK extraction. Install it with: pip install UnityPy"
        ) from exc

    apk_path = Path(apk_path)
    out_root = Path(output_root)
    extracted_count = 0

    with _open_inner_apk(apk_path) as apk:
        names = apk.namelist()
        catalog_map: dict[str, str] = {}
        if "assets/aa/catalog.json" in names:
            with apk.open("assets/aa/catalog.json") as f:
                catalog = Catalog(f)
                catalog_map = catalog.fname_map

        bundle_entries = [n for n in names if n.startswith("assets/aa/Android/") and not n.endswith("/")]
        total = len(bundle_entries)

        for idx, entry in enumerate(bundle_entries, start=1):
            bundle_name = Path(entry).name
            asset_path = catalog_map.get(bundle_name)

            # Fast filter when catalog.json is present: only unpack chart bundles
            if catalog_map and (
                not asset_path
                or not asset_path.startswith("Assets/Tracks/")
                or not asset_path.endswith(".json")
            ):
                continue

            if progress_cb:
                progress_cb(idx, total, asset_path or bundle_name)

            raw_bytes = apk.read(entry)
            env = UnityPy.load(raw_bytes)
            for obj in env.objects:
                if obj.type.name != "TextAsset":
                    continue
                data = obj.read()
                text = getattr(data, "text", None)
                if not text:
                    raw_script = getattr(data, "script", b"")
                    if isinstance(raw_script, (bytes, bytearray)):
                        text = raw_script.decode("utf-8", errors="ignore")
                if not text or '"judgeLineList"' not in text:
                    continue

                if asset_path:
                    dest = out_root / asset_path
                else:
                    # Fallback path if catalog.json was replaced by catalog.bin in a newer Unity build
                    obj_name = getattr(data, "m_Name", None) or getattr(data, "name", bundle_name)
                    safe_name = obj_name if obj_name.endswith(".json") else f"{obj_name}.json"
                    dest = out_root / "Assets" / "Tracks" / bundle_name / safe_name

                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(text, encoding="utf-8")
                extracted_count += 1

    return extracted_count


def import_chart_json(
    chart_file: str | Path,
    song_id: str,
    difficulty: str,
    output_root: str | Path = ".",
) -> Path:
    """Copies a standalone Phigros chart JSON into ./Assets/Tracks/<song_id>/Chart_<difficulty>.json."""
    src = Path(chart_file)
    data = json.loads(src.read_text(encoding="utf-8"))
    if "judgeLineList" not in data or "formatVersion" not in data:
        raise ValueError("Selected file does not look like an official Phigros chart JSON.")

    dest = Path(output_root) / "Assets" / "Tracks" / song_id / f"Chart_{difficulty}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return dest
