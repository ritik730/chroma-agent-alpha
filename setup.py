from setuptools import setup, find_packages

setup(
    name="chroma",
    version="1.0.0",
    description="Autonomous chromatography data engine and GNN deconvolution pipeline",
    author="Devendra Kataria",
    author_email="ritikkataria1310@gmail.com",
    url="https://github.com/ritik730/chroma-agent-alpha",
    packages=find_packages(include=["chroma", "chroma.*"]),
    install_requires=[
        "numpy>=1.20",
        "scipy>=1.8",
        "pandas>=1.4",
        "polars>=0.17",
        "netCDF4>=1.5",
        "matplotlib>=3.5",
        "matchms>=0.18",
        "torch>=2.0",
        "torch_geometric>=2.3",
        "fastapi>=0.90",
        "uvicorn>=0.20",
        "python-dotenv>=1.0",
        "requests>=2.28",
        "zarr>=2.14",
    ],
    python_requires=">=3.10,<3.13",
)
