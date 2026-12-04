# Run the Eyedim test suite and compile all application modules.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$python = if ($env:EYEDIM_PYTHON) { $env:EYEDIM_PYTHON } else { "python" }

& $python -m py_compile `
    eyedim.pyw eyedim_app.py eyedim_core.py eyedim_monitors.py `
    eyedim_refresh.py eyedim_state.py eyedim_settings.py eyedim_gamma.py `
    eyedim_brightness.py eyedim_winapi.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $python -m unittest discover -s tests -p "test_*.py" -v
exit $LASTEXITCODE
