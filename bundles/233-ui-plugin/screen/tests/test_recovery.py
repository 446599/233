"""Replay U1 startup against the pinned and patched C++ discovery methods."""
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PIN = '4edbd50feb36e47d072b5cd4e516b9792b8b4ea9:02-屏幕层/233-screen/'


class DiscoveryReplay(unittest.TestCase):
    def test_startup_and_restart(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for file in ('src/api/moonraker_client.cpp', 'src/api/moonraker_discovery_sequence.cpp',
                         'include/moonraker_discovery_sequence.h', 'lib/libhv/cpputil/json.hpp'):
                (root/file).parent.mkdir(parents=True, exist_ok=True)
                (root/file).write_bytes(subprocess.check_output(['git', 'show', PIN+file], cwd=HERE))
            for fixed in (False, True):
                if fixed:
                    subprocess.run(['git','apply','--no-index',HERE.parent/'u1_discovery.patch'],
                                   cwd=root,check=True)
                source = (root/'src/api/moonraker_discovery_sequence.cpp').read_text()
                client = (root/'src/api/moonraker_client.cpp').read_text()
                header = (root/'include/moonraker_discovery_sequence.h').read_text()

                def section(text, start, end):
                    a = text.index(start)
                    return text[a:text.index(end, a)]

                # Use the real server.info gate, retry scheduling and RPC subscription.
                # The fixture replaces unrelated hardware enumeration and UI work.
                code = section(source,'bool MoonrakerDiscoverySequence::is_stale()',
                               'void MoonrakerDiscoverySequence::start(')
                code += section(source,'bool MoonrakerDiscoverySequence::defer_discovery(' if fixed
                                else 'void MoonrakerDiscoverySequence::continue_discovery(',
                                'void MoonrakerDiscoverySequence::continue_discovery_objects(')
                code += section(source,'void MoonrakerDiscoverySequence::send_discovery_subscribe(',
                                'void MoonrakerDiscoverySequence::finish_discovery_subscription(')
                (root/'methods.inc').write_text(code)
                (root/'start.inc').write_text(section(source,'    on_complete_discovery_ = std::move(',
                                                       '    // Step 0:'))
                (root/'reset.inc').write_text(section(header,'    void reset_completion() {','    /// See IMoonrakerClient'))
                (root/'tick.inc').write_text(section(client,'    ConnectionState state = connection_state_.load();\n    if (state == ConnectionState::',
                                                      '    if (state == ConnectionState::RECONNECTING)'))
                if fixed:
                    self.assertIn('discovery_.klippy_disconnected();',client)
                    self.assertIn('discovery_.retry_deferred();',(root/'tick.inc').read_text())
                subprocess.run(['c++','-std=c++17','-I',root,'-I',root/'lib/libhv/cpputil',
                                '-DFIXED='+str(int(fixed)),HERE/'recovery.cpp','-o',root/'test'],check=True)
                subprocess.run([root/'test'],check=True)


if __name__=='__main__':
    unittest.main()
