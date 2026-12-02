# Repository workflow

- After completing requested changes, validate them, build the Windows installer
  with `scripts/build.ps1`, and verify its packaged contents and startup before
  committing and creating a new annotated Git tag, unless the user explicitly
  asks otherwise.
- Keep the application version, installer version, update metadata and release
  tag consistent. Use a new patch version for a new installer release.
- Report the installer path, commit and tag when finished.
- Preserve existing tags. Commit only task-related changes.
