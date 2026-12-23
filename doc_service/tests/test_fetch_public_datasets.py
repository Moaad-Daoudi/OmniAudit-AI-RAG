from pathlib import Path

import pytest

from doc_service.tools.fetch_public_datasets import safe_target


@pytest.mark.parametrize(
    "name", ["../x.jpg", "a/../../x.jpg", "/x.jpg", "C:/x.jpg", "a\\x.jpg", "run.py", "x.exe", ""]
)
def test_unsafe_names_are_refused(name):
    assert safe_target(Path("root"), name) is None


def test_data_files_keep_their_folder():
    assert safe_target(Path("root"), "test/images/a.JPG") == Path("root/test/images/a.JPG")
