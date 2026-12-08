# Installation

## pip

```bash
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python cropwater_rs.py
```

## Conda

```bash
conda env create -f environment.yml
conda activate cropwater-rs
python cropwater_rs.py
```

A clean Python 3.12 environment is recommended for the public release. Tkinter is normally bundled with official Windows Python installers. CDSE access requires user-owned OAuth credentials.

## Optional: EarthDaily Agriculture pipeline

The second NDVI pipeline uses the `earthdaily-agriculture` package, which is distributed as a wheel
and is **not** on PyPI. Install it into the same environment:

```bash
pip install path\to\earthdaily_agriculture-<version>-py3-none-any.whl
```

Credentials are read from a `.env` file, selected in the app (card 2) or found by the package, or
from environment variables. Use `ENVIRONMENT=prod|preprod` and either
`<ENV>_API_USERNAME`, `<ENV>_API_PASSWORD`, `<ENV>_API_CLIENT_ID`, `<ENV>_API_CLIENT_SECRET`, or
`<ENV>_EDS_API_TOKEN`. Never commit the `.env` file or the wheel.

Without the package, CropWater-RS runs normally with CDSE only. Selecting the EarthDaily source then
shows an installation message.
