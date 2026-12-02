# Legacy: needs the cookiecutter Docker setup (compose/, production.yml), removed
# on 2026-12-02; it does not work against the live site. Use
# `commands.py production-db-to-local` (docs/install.rst).
from subprocess import check_output

docker_id_cmd = 'docker ps | grep python_podcast_production_postgres | cut -d " " -f 1'
postgres_id = check_output(docker_id_cmd, shell=True).decode("utf-8").replace("\n", "")[:12]
print(postgres_id)

backup_cmd = 'docker-compose -f production.yml run postgres backup | cut -d " " -f 5'
backup_lines = check_output(backup_cmd, shell=True).decode("utf-8").split("\n")
backup_name = None
for line in backup_lines:
    if "backup" in line:
        # there are weird escape sequences in backup_name
        backup_name = "".join([c for c in line if c.isalnum() or c in {".", "_"}])
assert backup_name is not None
print(backup_name)

copy_cmd = f"docker cp {postgres_id}:/backups/{backup_name} backups"
print(copy_cmd)
result = check_output(copy_cmd, shell=True)
print(result)

ssh_cmd = f"scp python-podcast:site/backups/{backup_name} backups"
print(ssh_cmd)
