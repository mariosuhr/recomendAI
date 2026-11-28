"""Read only the history CSVs from an export, without extracting paths."""

from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile, BadZipFile
from recomendai.errors import AppError
from recomendai.importers.csv import MAX_FILE_BYTES

MAX_ZIP_BYTES = 50 * 1024 * 1024
MAX_ZIP_ENTRIES = 10_000
MAX_UNCOMPRESSED_BYTES = 200 * 1024 * 1024


def read_export(data):
    if len(data) > MAX_ZIP_BYTES:
        raise AppError("FILE_TOO_LARGE", "O ZIP excede 50 MiB.", 413)
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if (
                len(entries) > MAX_ZIP_ENTRIES
                or sum(entry.file_size for entry in entries) > MAX_UNCOMPRESSED_BYTES
            ):
                raise AppError(
                    "INVALID_ZIP", "O ZIP excede os limites de entradas ou conteúdo.", 422
                )
            found = {}
            for entry in entries:
                path = PurePosixPath(entry.filename.replace("\\", "/"))
                if path.is_absolute() or ".." in path.parts or ":" in entry.filename:
                    raise AppError("INVALID_ZIP", "O ZIP contém um caminho inseguro.", 422)
                name = path.name.lower()
                if entry.is_dir() or name not in {"ratings.csv", "watched.csv"}:
                    continue
                if name in found or entry.flag_bits & 1:
                    raise AppError("INVALID_ZIP", "CSV duplicado ou criptografado no ZIP.", 422)
                if entry.file_size > MAX_FILE_BYTES:
                    raise AppError("FILE_TOO_LARGE", "Cada CSV pode ter até 10 MiB.", 413)
                with archive.open(entry) as stream:
                    found[name] = stream.read(MAX_FILE_BYTES + 1)
                if len(found[name]) > MAX_FILE_BYTES:
                    raise AppError("FILE_TOO_LARGE", "Cada CSV pode ter até 10 MiB.", 413)
            if "ratings.csv" not in found:
                raise AppError("INVALID_ZIP", "O ZIP não contém ratings.csv.", 422)
            return found["ratings.csv"], found.get("watched.csv")
    except (BadZipFile, RuntimeError, NotImplementedError, EOFError, ValueError) as exc:
        raise AppError("INVALID_ZIP", "ZIP inválido, corrompido ou não suportado.", 422) from exc
