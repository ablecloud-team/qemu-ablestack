"""Exercise the RPM patch's actual C result handling without building a VM."""

from pathlib import Path
import subprocess
import tempfile
import unittest


class MirrorWrite(unittest.TestCase):
    def test_write_results(self):
        patch = Path(__file__).resolve().parents[1] / 'SOURCES/qemu-colo-mirror-errno.patch'
        body = patch.read_text().split('+static int filter_write', 1)[1].split('\n+}', 1)[0]
        function = 'static int filter_write' + body.replace('\n+', '\n') + '\n}'
        source = r"""
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdint.h>
#include <sys/mman.h>
#include <unistd.h>
typedef struct { int chr_out; } MirrorState;
static bool connected;
static int short_write;
static int short_reports;
#define error_report(...) short_reports++
#define qemu_chr_fe_backend_open(be) connected
static int qemu_chr_fe_write_all(int *fd, const uint8_t *buf, int len)
{
    if (!connected) { errno = EIO; return -1; }
    if (short_write) { return len - 1; }
    return write(*fd, buf, len);
}
""" + function + r"""
int main(void)
{
    const uint8_t frame[] = {0, 1, 2, 3};
    MirrorState s = {memfd_create("frame", MFD_ALLOW_SEALING)};
    assert(s.chr_out >= 0);
    assert(filter_write(&s, frame, 4) == -ENOTCONN);
    connected = true;
    assert(filter_write(&s, frame, 4) == 4);
    short_write = 1;
    assert(filter_write(&s, frame, 4) == -EIO && short_reports == 1);
    short_write = 0;
    assert(fcntl(s.chr_out, F_ADD_SEALS, F_SEAL_WRITE) == 0);
    int result = filter_write(&s, frame, 4);
    errno = EPIPE;
    assert(result == -EPERM);
    close(s.chr_out);
    assert(filter_write(&s, frame, 4) == -EBADF);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            executable = Path(tmp) / 'mirror-test'
            subprocess.run(['cc', '-Wall', '-Werror', '-x', 'c', '-', '-o', executable],
                           input=source, text=True, check=True)
            subprocess.run([executable], check=True)
