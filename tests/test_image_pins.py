import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Dependabot updates the compose files but not the workflow
FILES = ['docker-compose-dev.yml', 'docker-compose-prod.yml', '.github/workflows/django.yml']


def tags_in(text, image):
    """An image's tags in `image:` lines and `docker run` commands, moving ones included."""
    # After a space: not the redis:6379 of an address
    return re.findall(rf'(?<=\s){image}:(\S+)', text)


def pins(image):
    return {name: tags_in((ROOT / name).read_text(), image) for name in FILES}


def test_tags_are_found_in_services_and_commands_but_not_in_addresses():
    text = """
      postgres:
        image: postgres:latest
        run: docker run -d --name db postgres:16.16
        env: DATABASE_URL=postgres://postgres:secret@db:5432/forum
    """

    assert tags_in(text, 'postgres') == ['latest', '16.16']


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
