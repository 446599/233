"""Create the persistent 233 settings on first boot; retain explicit legacy choices."""
import configparser
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile


def initialize(directory, template):
    target = directory / '233.ini'
    if target.exists():
        return
    config = configparser.ConfigParser(interpolation=None, strict=False, delimiters=(':', '='))
    with template.open(encoding='utf-8') as stream:
        config.read_file(stream)
    legacy = directory / 'extended2.cfg'
    if legacy.is_file():
        previous = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            with legacy.open(encoding='utf-8-sig') as stream:
                previous.read_file(stream)
        except (configparser.ParsingError, UnicodeDecodeError) as error:
            # Leave the malformed original available for inspection.
            print(f'233 settings: malformed legacy INI ({type(error).__name__}); '
                  f'using 233 defaults; inspect {legacy}', file=sys.stderr)
        else:
            config.read_dict(previous)
    # The inherited online channels distribute PAXX images. Selecting one
    # again on 233 must be an intentional switch to that firmware family.
    config.set('components', 'upgrade', 'none')
    with NamedTemporaryFile(mode='w', dir=directory, delete=False, encoding='utf-8') as tmp:
        pending = Path(tmp.name)
        try:
            config.write(tmp, space_around_delimiters=False)
            tmp.flush()
            os.fsync(tmp.fileno())
            # Publish a complete file once, even if setup is started twice.
            try:
                os.link(pending, target)
            except FileExistsError:
                pass
        finally:
            pending.unlink()


if __name__ == '__main__':
    initialize(Path('/home/lava/printer_data/config/extended'), Path('/usr/local/share/233/233.ini'))
