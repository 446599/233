import os, re, sys, tempfile
from pathlib import Path
def cfg_values(text, values):
    """Set only scalar keys in [ace], leaving other sections intact."""
    lines = text.splitlines(keepends=True)
    start = next(i for i, line in enumerate(lines) if line.strip() == '[ace]')
    end = next((i for i in range(start + 1, len(lines))
                if re.match(r'^\s*\[[^]]+\]\s*$', lines[i])), len(lines))
    result = []
    seen = set()
    for line in lines[start+1:end]:
        m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*:', line)
        if m and m[1] in values:
            if m[1] not in seen:
                result.append(f'{m[1]}: {values[m[1]]}\n')
                seen.add(m[1])
        else:
            result.append(line)
    missing = [f'{key}: {value}\n' for key, value in values.items() if key not in seen]
    return ''.join(lines[:start+1] + missing + result + lines[end:])

p=Path(sys.argv[1])
old=p.read_text()
new=cfg_values(old,{'enable_web': 'false', 'web_dir': '/userdata/233-apps/multiace/latest/web', 'i18n_dir': '/userdata/233-apps/multiace/latest/i18n'})
if old != new:
    st=p.stat()
    fd,name=tempfile.mkstemp(dir=p.parent,prefix='.ace-web-')
    with os.fdopen(fd,'w') as f: f.write(new)
    os.chmod(name,st.st_mode & 0o777)
    os.chown(name,st.st_uid,st.st_gid)
    os.replace(name,p)
