"""Keep the runtime templates; the unpacked template has an MSIX-reserved content manifest."""
from PyInstaller.utils.hooks import collect_data_files

datas = collect_data_files("docx", includes=["templates/default.docx", "templates/default-*.xml"])
