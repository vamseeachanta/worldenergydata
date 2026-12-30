"""Bundle the two public loader inputs without duplicating tracked CSVs."""

from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py


class BuildWithFieldTables(build_py):
    def run(self):
        super().run()
        source = Path("data/modules/offshore_assets/curated")
        target = Path(self.build_lib) / "worldenergydata/field_development"
        for name in ("world_fields_2014.csv", "world_facilities_2014.csv"):
            self.copy_file(str(source / name), str(target / name))


setup(cmdclass={"build_py": BuildWithFieldTables})
