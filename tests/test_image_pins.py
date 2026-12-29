import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Dependabot updates the compose files but not the workflow
FILES = ['docker-compose-dev.yml', 'docker-compose-prod.yml', '.github/workflows/django.yml']


def pins(image):
    """Each file's versions of an image, in `image:` lines and `docker run` commands."""
    # After a space: not the redis:6379 of an address
    return {
        name: re.findall(rf'(?<=\s){image}:(\d\S*)', (ROOT / name).read_text())
        for name in FILES
    }


@pytest.mark.parametrize('image', ['postgres', 'redis'])
def test_dev_prod_and_ci_use_the_same_image_version(image):
    found = pins(image)

    assert all(found.values()), found
    assert len({tag for tags in found.values() for tag in tags}) == 1, found


@pytest.mark.parametrize(
    'image, patch_version',
    # Postgres has two parts, Redis three: with fewer the tag moves to newer releases
    [('postgres', r'\d+\.\d+'), ('redis', r'\d+\.\d+\.\d+-alpine')],
)
def test_images_are_pinned_to_a_patch_version(image, patch_version):
    for name, tags in pins(image).items():
        for tag in tags:
            assert re.fullmatch(patch_version, tag), f'{image}:{tag} in {name}'
