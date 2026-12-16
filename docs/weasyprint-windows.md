# WeasyPrint on Windows

The HTML PDF renderer needs native Pango/GObject libraries in addition to the Python packages in `backend/requirements.txt`.

Install MSYS2 and its UCRT64 Pango package from PowerShell:

```powershell
winget install --id MSYS2.MSYS2 --exact --source winget
& C:\msys64\usr\bin\bash.exe -lc 'pacman -Sy --needed --noconfirm mingw-w64-ucrt-x86_64-pango'
```

The renderer automatically discovers `C:\msys64\ucrt64\bin`, with `C:\msys64\mingw64\bin` as a fallback. No global PATH change is needed. For a custom installation, set the variable in the shell that starts the backend or test:

```powershell
$env:WEASYPRINT_DLL_DIRECTORIES = 'D:\msys64\ucrt64\bin'
```

Run the real rendering regression from the repository root:

```powershell
.\.venv\Scripts\python.exe backend/test_pdf.py
```

The script verifies three pages, section breaks, page totals, diagonal watermarks and page bounds, and writes `backend/test_premium_output.pdf`. Restart any running backend after installing native libraries so a previously failed import is not reused.

Official setup and DLL configuration: https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#windows
