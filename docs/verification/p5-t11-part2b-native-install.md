# Install native CAD for the Arch Linux pilot

PanelFlow uses FreeCAD for exact STEP export and independent reopening. Its own AppImage includes the CAD worker and verification tools. FreeCAD is supplied separately so its Open CASCADE kernel, Python modules, and shared libraries stay at the versions used by the verified CAD tests. The initial pilot covers Arch Linux x86_64.

## Download and verify

Download `FreeCAD_1.0.2-conda-Linux-x86_64-py311.AppImage` from the [official FreeCAD 1.0.2 release](https://github.com/FreeCAD/FreeCAD/releases/expanded_assets/1.0.2). This build contains FreeCAD **1.0.2**, OCCT **7.8.1**, and bundled Python **3.11**. The Arch repository’s FreeCAD package is a different build. Keep the official archive for reinstalling.

The download is approximately 759 MiB and the extracted runtime uses about 3 GiB. Allow around 5 GiB free for the first installation if the download and PanelFlow data share a filesystem. Allow additional space when replacing a runtime because previously verified generations are retained.

From the directory containing the downloaded archive, verify it with:

```sh
sha256sum FreeCAD_1.0.2-conda-Linux-x86_64-py311.AppImage
```

The expected SHA-256 is `e00be00ad9fdb12b05c5002bfd1aa2ea8126f2c1d4e2fb603eb7423b72904f61`. Use the official archive if the checksum differs. The installer independently checks the same digest before it runs the archive’s extraction command.

## Install and verify with PanelFlow

Run the Phase B PanelFlow AppImage from a terminal as your ordinary user. Adjust the filenames or quote their full paths if the files are in different directories.

```sh
chmod u+x electrical-panel-design-frontend_0.1.0_amd64.AppImage
./electrical-panel-design-frontend_0.1.0_amd64.AppImage cad install FreeCAD_1.0.2-conda-Linux-x86_64-py311.AppImage
./electrical-panel-design-frontend_0.1.0_amd64.AppImage cad verify
```

If using PanelFlow’s extract-and-run launch mode, put `--appimage-extract-and-run` immediately after the AppImage filename and before `cad`. The management commands use the packaged backend. They require no repository, Python environment, database connection, or administrator account. The native launcher uses the extracted FreeCAD files and runs offscreen.

The installer checks the complete extraction against PanelFlow’s pinned manifest and tests a STEP export, preview mesh, and independent reopen before activation. It stores the runtime under `native-cad/` in the standard PanelFlow application data directory. A failed or interrupted install leaves the previous activation in place. Rerun the same command to retry. For a deliberately isolated CLI installation, both commands accept `--data-dir`; use the matching desktop data root for normal GUI use.

## Read the result

Open **CAD jobs & documentation** and choose **Verify native CAD** after installation or repair. A verified runtime enables new STEP requests for eligible saved revisions. Project editing, design operations, GLB, drawings, and existing verified STEP downloads are available independently of native capability.

| Status | What to do |
| --- | --- |
| Unavailable | Install the pinned archive using `cad install`. |
| Damaged runtime | Verify the original download and reinstall. Keep the extracted tree read-only. |
| Unsupported runtime | Check the exact archive filename and the Linux x86_64 target. |
| Missing dependency | Reinstall to restore missing bundled files. The host needs the x86-64 ELF loader, glibc, Bash, and standard file utilities. If the complete pinned tree still fails, record the status for the pilot operator to investigate host library compatibility. |
| Probe failed | Run `cad verify` from the terminal to retry native export and independent reopen. |

For development tests, `PANEL_NATIVE_RUNTIME` can select a separately extracted reference when there is no managed activation. The override must match the same manifest. A previously used writable FreeCAD tree may contain Python bytecode created after extraction. Use a fresh managed install for the desktop pilot.
