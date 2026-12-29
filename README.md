# RDR2 Open Source Project — NEWYORKGOONER

A GoldHEN plugin source package for **Red Dead Redemption 2 on PlayStation 4**, title ID **CUSA15698**, game version **01.14**. It builds a PS4 PRX/FSELF with the OpenOrbis PS4 toolchain and GoldHEN hook library.

This targets that PS4 game build only. It is not Rockstar Games source code and is not affiliated with Rockstar Games. No game EBOOT or RPF files are included.

## Build on Windows

The minimal OpenOrbis and LLVM-MinGW toolchain components used by this project are bundled under `toolchain/`. From this folder, run:

```bat
build.bat
```

The PRX, ELF, OELF, object files, and response file are written to `build/`. The build script was tested with the bundled tools.

## Contents

- `src/` — plugin source, native offsets, UI, features, and configuration.
- `dumped_offsets/` — CUSA15698 01.14 JSON/CSV/text native reports, native declarations, and scanner helpers. Input SHA-256 values are retained; local machine paths are not.
- `tests/` — host-side regression tests.
- `tools/` — offset retargeting script and versioned offset report.
- `toolchain/` — OpenOrbis PS4 headers, libraries, linker script, FSELF tools, and the LLVM-MinGW components required by `build.bat`, with their license files.
- `Makefile` and `build.bat` — build entry points.

The Recovery, balance-setting, ped-spawning, and teleport actions added here are Story Mode-gated. Online role ranks, online XP, award grants, and online gold actions are not included.
please note this is just a enhanced build of cowboymenu 



## to disable offline/online check 
look for ```OFF_NETWORK_IS_IN_SESSION``` in features.c and delete blocks containing the check. 
+ offsets.h look for
```
#define OFF_NETWORK_IS_IN_SESSION                           0x2005100ULL   // 0xCA97246103B63917 NETWORK_IS_IN_SESSION
```

and add // at the beginning the online/offline check would be disabled 

ai went rouge when i compiled it to a zip it added online offline check not in the mood to remove them just do what the instruction above says
enjoy


