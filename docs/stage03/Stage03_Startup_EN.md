# Stage 3 Python 314 and DeepSeek Startup

Stage 3 owner: CUN Zhuohong

Student ID: 60580313

This procedure starts the complete project with Python 3.14 and DeepSeek. The source archive contains configuration templates. Each operator supplies a private credential locally. The same Trader, risk discussion and portfolio interfaces remain in use.

## 1 Create an isolated Python 314 environment

Open PowerShell in the repository root, where `pyproject.toml` is located. Check the installed interpreter and create a separate environment.

```powershell
py -3.14 --version
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-py314.lock
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip check
```

If `.venv` already exists, check its interpreter before reusing it. A virtual environment created with another Python version does not become Python 3.14 when the global interpreter changes. Preserve an existing environment separately rather than installing this project into an unrelated one.

The lock file supplies the recorded dependency versions, including the development checks. Installing the editable project with `--no-deps` then uses those installed dependencies. Use this environment's executable for every command. This avoids mixing the project with packages under the Windows user site directory.

For Linux or macOS, use `python3.14 -m venv .venv` and replace the Windows executable path with `.venv/bin/python`.

## 2 Select the DeepSeek profile

Keep `.env` beside `pyproject.toml`. Create it from the DeepSeek template only if it does not already exist.

```powershell
if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.deepseek.example' -Destination '.env'
} else {
    Write-Host 'Existing .env retained. Review its provider and model settings.'
}
```

The profile selects DeepSeek for both model tiers and uses `deepseek-flash` for each. The shared built-in defaults still support other providers. A DeepSeek key alone does not select DeepSeek when the effective provider remains OpenAI.

| Setting | DeepSeek profile value |
| --- | --- |
| `TRADINGAGENTS_LLM_PROVIDER` | `deepseek` |
| `TRADINGAGENTS_DEEP_THINK_PROVIDER` | `deepseek` |
| `TRADINGAGENTS_QUICK_THINK_PROVIDER` | `deepseek` |
| `TRADINGAGENTS_DEEP_THINK_LLM` | `deepseek-flash` |
| `TRADINGAGENTS_QUICK_THINK_LLM` | `deepseek-flash` |
| Base and tier backend URLs | `https://api.deepseek.com` |
| `DEEPSEEK_API_KEY` | A private local credential |

Existing process environment variables take precedence over `.env`. An older tier override can therefore keep one tier on a different provider. To select the DeepSeek profile explicitly for this PowerShell session, use the following settings.

```powershell
$env:TRADINGAGENTS_LLM_PROVIDER = 'deepseek'
$env:TRADINGAGENTS_DEEP_THINK_PROVIDER = 'deepseek'
$env:TRADINGAGENTS_QUICK_THINK_PROVIDER = 'deepseek'
$env:TRADINGAGENTS_DEEP_THINK_LLM = 'deepseek-flash'
$env:TRADINGAGENTS_QUICK_THINK_LLM = 'deepseek-flash'
$env:TRADINGAGENTS_LLM_BACKEND_URL = 'https://api.deepseek.com'
$env:TRADINGAGENTS_DEEP_THINK_BACKEND_URL = 'https://api.deepseek.com'
$env:TRADINGAGENTS_QUICK_THINK_BACKEND_URL = 'https://api.deepseek.com'
```

## 3 Enter the private credential

The following credential entry hides the key while it is entered. It sets the credential for this PowerShell session and its child processes. It does not write the key into the repository or into command history.

```powershell
$DeepSeekSecret = Read-Host 'DeepSeek API key' -AsSecureString
$env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new('', $DeepSeekSecret).Password
Remove-Variable DeepSeekSecret
```

Alternatively, enter the key in the local `.env` file with a private editor. Keep that file outside version control. The repository already ignores `.env` and `.env.enterprise`. Do not replace the blank template value with a real key in a submitted file.

## 4 Check local configuration before a live run

```powershell
.\.venv\Scripts\python.exe src/main.py doctor
```

The report lists the effective deep and quick providers, models, endpoint selection and required credential variable names. Credential values are never displayed. Missing prerequisites return a nonzero exit code with an actionable message.

The doctor command does not construct a model client or contact a service. A local pass confirms configuration only. It does not establish key validity, account balance, model access or network availability.

For checks that deliberately do not require provider credentials, use the explicit offline option.

```powershell
.\.venv\Scripts\python.exe src/main.py doctor --offline
$Stage3TestTemp = Join-Path $env:SystemRoot 'Temp'
$env:TEMP = $Stage3TestTemp
$env:TMP = $Stage3TestTemp
.\.venv\Scripts\python.exe -X utf8 -m pytest test/offline
.\.venv\Scripts\python.exe examples/stage03_handoff.py --case normal
.\.venv\Scripts\python.exe examples/stage03_handoff.py --case review
.\.venv\Scripts\python.exe examples/stage03_handoff.py --case disabled
```

The examples use fixed model replies with actual module functions. They are deterministic interface checks, rather than authenticated online analysis.

UTF-8 mode avoids the default GBK decoding used by some Windows installations.
The test temporary directory must be writable and outside the user profile,
because an existing cache-isolation assertion rejects paths beneath that profile.

## 5 Start an analysis

After the local configuration check passes, start the CLI from the repository root.

```powershell
.\.venv\Scripts\python.exe src/main.py
```

The CLI asks for the remaining analysis inputs. The installed `tradingagents` command is the equivalent entry point when the virtual environment is active. Importing `src/main.py` does not start a graph or make a provider call.

A live analysis sends requests to the selected model and data services. Authentication, quota, model permissions and network failures remain real failures. Missing credentials are not replaced with simulated answers or a Hold decision.

## 6 Configure the selected data services

The DeepSeek key authenticates the model service only. It does not configure market-data services.

| Selected feature | Local requirement |
| --- | --- |
| FRED macro tools | `FRED_API_KEY` when those tools are used |
| SEC EDGAR filings | An identifying `SEC_EDGAR_USER_AGENT` with the operator's contact details |
| Other credentialed vendors | The selected vendor's own account settings |
| Offline tests and receiving examples | No live service credentials |

FRED reports a configuration error when its key is missing. The current EDGAR adapter has a default identifier, but an operator should set a real contact identity for its requests. These settings are separate from the required DeepSeek credential. There is no need to fill every provider key in the general `.env.example`.

## 7 Resolve common startup failures

| Observed result | Check |
| --- | --- |
| `OPENAI_API_KEY` is requested during a DeepSeek run | Inspect both tier providers and process overrides with doctor |
| A Python 314 user-site path appears in the traceback | Run the explicit project virtual-environment executable |
| Pydantic V1 compatibility warning appears | Reinstall the locked dependencies in a Python 3.14 environment and check `pip check` |
| Doctor passes but a service call fails | Check the actual account, selected model, quota, network and data-service configuration |
| A local `.env` setting appears ineffective | Check whether the same variable already exists in the process environment |

Keep the local credential file and installed environment out of the submitted source. Submit the source, configuration templates, tests and recorded verification results through the normal personal-branch workflow.
