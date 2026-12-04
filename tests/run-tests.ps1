# Run the Eyedim test suite and compile all application modules.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$python = if ($env:EYEDIM_PYTHON) { $env:EYEDIM_PYTHON } else { "python" }

& $python -c "import glob, py_compile; files = glob.glob('eyedim*.py') + glob.glob('eyedim_ui/*.py') + ['eyedim.pyw']; [py_compile.compile(f, doraise=True) for f in files]"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $python -m unittest discover -s tests -p "test_*.py" -v
exit $LASTEXITCODE
