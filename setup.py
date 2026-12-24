from setuptools import setup, find_packages

setup(
    name="chroma",
    version="1.0.0",
    description="Autonomous chromatography data engine: deterministic CDF/mzML/qgd parse, VarPro-EMG deconvolution, Stein-Scott spectral match (MSI 1-4)",
    author="Devendra Kataria",
    url="https://github.com/ritik730/chroma-agent-alpha",
    packages=find_packages(include=["chroma", "chroma.*"]),
    install_requires=[
        "numpy>=1.20",
        "scipy>=1.8",
        "pandas>=1.4",
        "netCDF4>=1.5",
        "matplotlib>=3.5",
        "fastapi>=0.90",
        "uvicorn>=0.20",
        "pyteomics>=4.0",
        "lxml>=4.9",
        "lamindb>=0.8",
        "openpyxl>=3.0",
        "zarr>=3.0",
    ],
    python_requires=">=3.10",
)
