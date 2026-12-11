"""Unit tests of suspicious paths detection"""

import pytest

from sonar.audit import suspicious_paths as sp


@pytest.mark.parametrize(
    ("func", "path", "expected"),
    [
        (sp.is_build_artifact, "target/classes/Foo.java", True),
        (sp.is_build_artifact, "src/main/Foo.java", False),
        (sp.is_build_artifact, "src/build.py", False),
        (sp.is_third_party, "web/node_modules/lib/index.js", True),
        (sp.is_third_party, "src/vendor/x.php", True),
        (sp.is_third_party, "src/app/x.php", False),
        (sp.is_generated, "src/gen/Foo.java", True),
        (sp.is_generated, "api/foo.pb.go", True),
        (sp.is_generated, "api/foo_pb2.py", True),
        (sp.is_generated, "ui/Form.Designer.cs", True),
        (sp.is_generated, "src/foo.py", False),
        (sp.is_test, "src/test/java/FooTest.java", True),
        (sp.is_test, "src/main/java/Foo.java", False),
    ],
)
def test_path_detection(func: object, path: str, expected: bool) -> None:
    """test_path_detection"""
    assert func(path) is expected


def test_directory_path() -> None:
    """A directory path counts its own name, a file path does not"""
    assert sp.is_build_artifact("a/dist", is_dir=True)
    assert not sp.is_build_artifact("a/dist")
