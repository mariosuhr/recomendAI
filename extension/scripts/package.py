"""Package only the reviewed production build, never local session data."""
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
build = root / 'dist'
manifest = json.loads((build / 'manifest.json').read_text())
if manifest.get('host_permissions') != ['https://recomendai-ashen.vercel.app/*']:
    raise SystemExit('O pacote pessoal deve usar somente a API de produção.')
if sorted(manifest.get('permissions', [])) != ['activeTab', 'alarms', 'storage']:
    raise SystemExit('As permissões mudaram; revise antes de empacotar.')
required = {'manifest.json', 'background.js', 'content.js', 'dashboard.js', 'dashboard.html'}
files = []
for path in sorted(build.rglob('*')):
    if path.is_symlink():
        raise SystemExit('Links simbólicos não são permitidos no pacote.')
    if not path.is_file():
        continue
    name = path.relative_to(build).as_posix()
    if name not in required and not (name.startswith('assets/') and path.suffix in {'.css', '.js'}):
        raise SystemExit(f'Arquivo inesperado no build: {name}')
    files.append((path, name))
if not required.issubset({name for _, name in files}):
    raise SystemExit('Build incompleto. Execute npm run build.')
releases = root / 'releases'
releases.mkdir(exist_ok=True)
archive = releases / f'recomendai-extension-{manifest["version"]}.zip'
with ZipFile(archive, 'w', compression=ZIP_DEFLATED) as output:
    for path, name in files:
        output.write(path, name)
digest = sha256(archive.read_bytes()).hexdigest()
archive.with_suffix('.zip.sha256').write_text(f'{digest}  {archive.name}\n')
with ZipFile(archive) as output:
    if output.testzip() is not None:
        raise SystemExit('Falha na integridade do ZIP.')
print(f'Pacote: {archive}\nArquivos: {len(files)}\nSHA256: {digest}')
