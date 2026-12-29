"""What the compose files and the database script keep from others on the network and the host."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def ports(name):
    services = yaml.safe_load((ROOT / name).read_text())['services']
    return [str(port) for service in services.values() for port in service.get('ports', [])]


def test_development_ports_are_open_to_this_machine_only():
    # Without the address Docker publishes on every interface, past the host's firewall
    published = ports('docker-compose-dev.yml')

    assert published
    assert [port for port in published if not port.startswith('127.0.0.1:')] == []


def test_production_publishes_no_ports():
    assert ports('docker-compose-prod.yml') == []


def test_the_database_password_is_not_on_a_command_line():
    # Arguments are in the host's process list; psql reads the environment instead
    script = (ROOT / 'docker/postgres/create-app-role.sh').read_text()

    assert 'app_password=' not in script
    assert '\\getenv app_password POSTGRES_APP_PASSWORD' in script
