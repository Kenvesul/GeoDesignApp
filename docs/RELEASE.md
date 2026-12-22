# Desktop files and Windows release checks

**Review build only.** An unsigned MSIX is not a released installer. A signature
would identify the publisher, not certify the engineering methods. The
[engineering review checklist](REVIEW_CHECKLIST.md) remains open.

## Project and report handling

- Open and save use the same `geodesignapp-project-v1` input schema. A project
  contains the title block, five module states and an optional National Annex.
  Known older v1 fields have defaults. Unknown versions and fields are rejected;
  do not change the version string to force a newer file to open.
- The reader limits UTF-8 JSON to 1 MiB and 12 levels, rejects duplicate keys
  and checks types, choices, finite values, individual limits and search work
  before altering the forms. Limits include 256 characters per metadata field,
  200 layers per table and 1,000 points per profile. Blank numeric entries can
  be drafts. **Opening a file is not an engineering check.** Recalculate to
  check relationships between inputs, see warnings and regenerate results.
- Save validates and writes to a temporary file beside the destination, flushes
  and synchronizes it, closes it and replaces the destination. Failure before
  replacement leaves the existing project intact. Keep backups: this is not a
  guarantee against disk failure, power loss, concurrent edits or network
  filesystem behavior. A failed Save As does not redirect later saves.
- Closing the app and a new, opened or sample project ask first if inputs changed
  since the last save. Cancel changes nothing.
- ReportLab paragraphs treat input and warning text as plain text, including
  angle brackets and ampersands. Tests extract the combined PDF and check the
  cover and each module. Review the exported layout before issue.

## Tests and dependency updates

Use a fresh test environment, separate from packaging. From the project root:

```powershell
py -3.14 -m venv build/test
.\build\test\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements.txt -r requirements-dev.txt
.\build\test\Scripts\python.exe -m pip check
.\build\test\Scripts\python.exe -m desktop.app --smoke-test
.\build\test\Scripts\python.exe -m pytest -q
.\build\test\Scripts\python.exe -m verification.audit --strict --output build/audit
```

Check every exit code. The smoke test runs the actual desktop entry point off
screen, round-trips a sample project in temporary storage, runs all five
analyses and plots, and reads the combined PDF and a slope DOCX. A successful
strict audit can still report REVIEW findings.

Edit direct dependencies in the three `.in` files. Regenerate the locks in
order (maintainer tool: uv 0.11.25, outside the app environment). The runtime
lock constrains both add-on locks. These commands deliberately refresh versions;
omit `--upgrade` to retain compatible pins.

```powershell
uv pip compile --python-version 3.12 --universal --no-header --generate-hashes --only-binary :all: --upgrade requirements.in -o requirements.txt
uv pip compile --python-version 3.12 --universal --no-header --generate-hashes --only-binary :all: --upgrade -c requirements.txt requirements-dev.in -o requirements-dev.txt
uv pip compile --python-version 3.12 --universal --no-header --generate-hashes --only-binary :all: --upgrade -c requirements.txt requirements-build.in -o requirements-build.txt
```

Review new sources, versions and hashes before accepting them. Test clean
installs on the CI platforms and rebuild the Windows package. Do not disable
[wheel and hash checks](https://pip.pypa.io/en/stable/topics/secure-installs/)
to work around a missing wheel.

## Unsigned Windows build

Use Windows x64, CPython 3.14 x64 and Windows SDK x64 tools (tested with SDK
10.0.26100.0). Start from a reviewed checkout. Do not install the test lock
in the packaging environment.

```powershell
py -3.14 -m venv build/package
.\build\package\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements.txt -r requirements-build.txt
.\build\package\Scripts\python.exe -m pip check
.\build\package\Scripts\python.exe tools/build_windows.py
```

The builder checks installed versions, uses [PyInstaller](https://pyinstaller.org/en/stable/usage.html)
and [MakeAppx](https://learn.microsoft.com/en-us/windows/msix/package/create-app-package-with-makeappx-tool),
unpacks the MSIX and runs its executable with `--smoke-test` before replacing
`dist/GeoDesignApp-3.0.0.0-x64.unsigned.msix`. It prints the SHA-256 of that
build. This tests the extracted program, **not** installation or Windows trust.
No installer is uploaded. For a particular SDK, pass its x64 directory to
`--sdk` at build time and `-Sdk` at signing time.

## Manual release gate

1. Review the unpacked files, dependencies and
   [third-party notices](THIRD_PARTY_NOTICES.md). Record the source
   commit, tool versions, test results and approved release identity.
2. Use an approved, valid code-signing certificate with private key access in
   `CurrentUser\My`. Rebuild with its exact subject as publisher and an
   approved four-part version. The local review publisher is a placeholder.
   See [Microsoft's MSIX signing instructions](https://learn.microsoft.com/en-us/windows/msix/package/sign-app-package-using-signtool).
3. On the authorized signing machine, supply an explicit certificate
   thumbprint and approved HTTPS RFC 3161 timestamp endpoint. Never include
   keys, passwords or certificate bundles in the repository.

```powershell
$thumbprint = Read-Host 'Approved certificate thumbprint'
$cert = Get-Item -LiteralPath "Cert:\CurrentUser\My\$thumbprint" -ErrorAction Stop
$version = Read-Host 'Approved four-part MSIX version'
.\build\package\Scripts\python.exe tools/build_windows.py --publisher $cert.Subject --version $version
if ($LASTEXITCODE -ne 0) { throw 'Build failed; do not sign an old package.' }
$timestamp = Read-Host 'Approved HTTPS timestamp URL'
.\tools\sign_windows.ps1 -Package "dist/GeoDesignApp-$version-x64.unsigned.msix" -Thumbprint $thumbprint -TimestampUrl $timestamp
```

The signing script checks the manifest identity, signs a copy and runs
[SignTool](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool)
verification including the timestamp. Only a successful run produces a
separate signed `.msix` and prints its hash. Do not bypass failures or add
trust exceptions. The original unsigned file stays unsigned.

4. Record the signed hash, verify the publisher and timestamp on a clean test
   machine, and test install, normal startup, project save/reopen, recalculation,
   exports, upgrade and uninstall. Check that existing projects survive.
   These checks require a real signed package and are **not** automated by the
   test suite. Do not distribute an unreviewed build.
