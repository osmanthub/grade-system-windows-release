"""Reject course content in the unpacked app. An empty library template is allowed by hash only."""
import hashlib, sys
from importlib.util import find_spec
from pathlib import Path
import docx
root = Path(sys.argv[1]).resolve()
assert root.is_dir()
doc_template=Path(docx.__file__).parent/'templates'/'default.docx'
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
files=0
denied=[]
for path in root.rglob('*'):
    rel=path.relative_to(root)
    if path.is_symlink() and not path.resolve().is_relative_to(root): denied.append(rel)
    if not path.is_file():continue
    files+=1
    ext=path.suffix.lower()
    if set(rel.parts) & {'data','output','_MACOSX','tests','examples','app_backups','user_data_backups','科目草稿','题型变更前备份','导入前备份','.git'}:
        denied.append(rel)
    # Only accept the two upstream PDFium version descriptors, verified against the installed wheels.
    if rel.as_posix() in {'_internal/pypdfium2/version.json','_internal/pypdfium2_raw/version.json'}:
        spec=find_spec(path.parent.name)
        if spec and digest(path)==digest(Path(spec.origin).with_name('version.json')):
            continue
    if ext in {'.xlsx','.xls','.xlsm','.csv','.pdf','.doc','.db','.sqlite','.sqlite3','.tsv','.bak','.log','.json','.numbers','.ods','.rtf','.pages','.jsonl'}:denied.append(rel)
    if ext=='.docx' and not (rel.as_posix().endswith('docx/templates/default.docx') and digest(path)==digest(doc_template)):denied.append(rel)
    if any(token in path.name for token in ['科目草稿','课程配置','自动保存','学生名单','课程记录索引','课程流程记录']):denied.append(rel)
    if path.name in {'GradeReview','GradeSystemReview.exe','backend_cli','backend_cli.exe'}:
        raw=path.read_bytes()
        if any(k.encode() in raw for k in ['/'+'Users/'+Path.home().name+'/', '学生个人成绩历史']):denied.append(rel)
assert files>50,files
assert any(root.rglob('ReviewSans.ttf')) and any(root.rglob('ReviewSans-OFL.txt'))
assert not denied,denied
print('Clean application files:',files)
