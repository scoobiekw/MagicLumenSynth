# Convert every video in a folder to HAP, the lightest format to play in a Media box, forwards or
# backwards. Clips with transparency become HAP Alpha, the others plain HAP. Your originals are only
# read: the copies go into a HAP folder inside the one you name, as .mov files.
#
#   powershell -ExecutionPolicy Bypass -File to_hap.ps1 "D:\Clips"
#   powershell -ExecutionPolicy Bypass -File to_hap.ps1 "D:\Clips" -Recurse -Out "E:\Clips HAP"
#
# Run it again after adding clips: the ones already converted are skipped (-Force does them again).
# It needs ffmpeg.exe and ffprobe.exe, on the PATH or beside this script, and nothing else.
# If anything fails, the window stays open until you press Enter, and to_hap.log beside the copies says
# what ffmpeg said about each clip that did.
param(
    [Parameter(Mandatory = $true, Position = 0)][string]$Folder,
    [string]$Out = "",                   # where the copies go (default: a HAP folder inside $Folder)
    [switch]$Recurse,                    # its subfolders too, kept as subfolders of $Out
    [switch]$Force                       # convert the ones already converted again
)
$ErrorActionPreference = "Stop"
$videos = ".mov", ".mp4", ".m4v", ".mkv", ".avi", ".webm", ".mxf", ".wmv", ".mpg", ".mpeg", ".m2ts", ".mts", ".ts"

# A window opened just for this script closes with it: after a failure, wait for the reader
function Wait-Reader {
    if ([Environment]::UserInteractive -and -not [Console]::IsInputRedirected) {
        try { [void](Read-Host "Press Enter to close") } catch { }      # (-NonInteractive: nobody to ask)
    }
}
trap {
    [Console]::Error.WriteLine("$_")
    Wait-Reader
    exit 1
}
# The lines of to_hap.log for a clip that failed: which, when, with what, and why
function Add-Log($shown, $why) {
    [void][IO.Directory]::CreateDirectory($Out)
    Add-Content -LiteralPath "$Out\to_hap.log" -Encoding UTF8 -Value (@("$(Get-Date -Format s)  $shown  ($version)") + @($why | ForEach-Object { "    $_" }))
}

function Find-Tool($name) {
    $beside = Join-Path $PSScriptRoot "$name.exe"
    if (Test-Path -LiteralPath $beside) { return $beside }
    $found = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { return $found.Source }
    throw "$name isn't on this computer. Install ffmpeg (winget install Gyan.FFmpeg), then open a new PowerShell; or put ffmpeg.exe and ffprobe.exe beside this script."
}

$ffmpeg, $ffprobe = (Find-Tool "ffmpeg"), (Find-Tool "ffprobe")
if (-not (& $ffmpeg -v quiet -encoders | Select-String -Pattern "^\s*V\S*\s+hap\s" -Quiet)) {
    throw "This ffmpeg can't write HAP ($ffmpeg). The full build can: winget install Gyan.FFmpeg"
}
$version = "$(& $ffmpeg -version | Select-Object -First 1)" -replace " Copyright.*"
$Folder = $Folder.Trim('"')             # "D:\Clips\" arrives with its closing quote
if (-not (Test-Path -LiteralPath $Folder -PathType Container)) { throw "No such folder: $Folder" }
$Folder = (Get-Item -LiteralPath $Folder).FullName.TrimEnd("\")
$Out = $Out.Trim('"')
$Out = $(if ($Out) { $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out) } else { "$Folder\HAP" }).TrimEnd("\")
if ($Out -eq $Folder) { throw "The copies can't go in the folder the originals are in: leave -Out off, or name another." }

$clips = @(Get-ChildItem -LiteralPath "$Folder\" -File -Recurse:$Recurse |
    Where-Object { $videos -contains $_.Extension.ToLower() -and -not $_.FullName.StartsWith("$Out\", "OrdinalIgnoreCase") } | Sort-Object FullName)
if (-not $clips) { "No videos in $Folder" + $(if (-not $Recurse) { " (-Recurse looks in its subfolders too)" }); exit 0 }
$names = @{}                            # clip.mov and clip.mp4 would both be clip.mov: those keep their type in the name
foreach ($c in $clips) { $names["$($c.DirectoryName)\$($c.BaseName)"] += 1 }

$done, $skipped, $failed, $bytes, $n = 0, 0, @(), 0, 0
foreach ($clip in $clips) {
    $n++
    $shown = $clip.FullName.Substring($Folder.Length + 1)
    $name = $clip.BaseName + $(if ($names["$($clip.DirectoryName)\$($clip.BaseName)"] -gt 1) { "_" + $clip.Extension.TrimStart(".") })
    $dir = $Out + $clip.DirectoryName.Substring($Folder.Length)
    $to, $part = "$dir\$name.mov", "$dir\$name.part"
    if (-not $Force -and (Test-Path -LiteralPath $to) -and (Get-Item -LiteralPath $to).LastWriteTime -ge $clip.LastWriteTime) {
        "[$n/$($clips.Count)] $shown - already converted"
        $skipped++
        continue
    }
    $info = (& $ffprobe -v error -select_streams v:0 -show_entries "stream=codec_name,pix_fmt,width,height,color_space:stream_tags=alpha_mode" -of json $clip.FullName | Out-String | ConvertFrom-Json)
    $s = @($info.streams)[0]
    if (-not $s -or -not $s.width) {
        "[$n/$($clips.Count)] $shown - FAILED: no video in it that ffmpeg can read"
        Add-Log $shown "no video in it that ffmpeg can read"
        $failed += $shown
        continue
    }
    if ($s.codec_name -eq "hap") {
        "[$n/$($clips.Count)] $shown - is HAP already, left as it is"
        $skipped++
        continue
    }
    # WebM keeps its transparency in a side stream that only the libvpx decoders read
    $webm = $s.tags.alpha_mode -eq "1" -and $s.codec_name -in "vp8", "vp9"
    $decoder = @(if ($webm) { "-c:v", $(if ($s.codec_name -eq "vp9") { "libvpx-vp9" } else { "libvpx" }) })
    $alpha = $webm -or $s.pix_fmt -match "^(yuva|rgba|argb|bgra|abgr|gbrap|ya\d)"
    # HAP's blocks are 4 x 4 pixels: another size is stretched up to the next multiple of 4. The scale below
    # goes by the size it is given, as ffmpeg has by then turned a clip that was filmed upright
    $w, $h = ([Math]::Ceiling($s.width / 4) * 4), ([Math]::Ceiling($s.height / 4) * 4)
    # HD video that doesn't name its color matrix is BT.709; ffmpeg would take it for BT.601
    $matrix = if ($s.color_space -in $null, "unknown" -and $s.height -ge 720) { ":in_color_matrix=bt709" }
    $kind = if ($alpha) { "HAP Alpha" } else { "HAP" }
    "[$n/$($clips.Count)] $shown - $($s.width)x$($s.height) $($s.codec_name) to $kind" +
        $(if ($w -ne $s.width -or $h -ne $s.height) { ", its sides stretched to multiples of 4, which HAP needs" })
    [void][IO.Directory]::CreateDirectory($dir)
    # ffmpeg keeps its errors (level 16) in a file too, for the log; its own rules for the name: \ before a :, %% for a %
    $said = Join-Path ([IO.Path]::GetTempPath()) "to_hap_$PID.txt"
    $env:FFREPORT = "file='" + $said.Replace("\", "/").Replace("'", "'\''").Replace("%", "%%") + "':level=16"
    try {
        & $ffmpeg -nostdin -y -v error -stats @decoder -i $clip.FullName -map 0:v:0 -map "0:a?" -c:a pcm_s16le -fps_mode passthrough `
            -vf "scale=ceil(iw/4)*4:ceil(ih/4)*4:flags=bicubic+accurate_rnd+full_chroma_int$matrix,format=rgba" `
            -c:v hap -format $(if ($alpha) { "hap_alpha" } else { "hap" }) -chunks 4 -f mov $part
        if ($LASTEXITCODE -eq 0) {
            Move-Item -LiteralPath $part -Destination $to -Force
            $done++
            $bytes += (Get-Item -LiteralPath $to).Length
        } else {
            "    FAILED: see ffmpeg's message above, and $Out\to_hap.log"
            Add-Log $shown @(Get-Content -LiteralPath $said -Encoding UTF8 -ErrorAction SilentlyContinue | Select-Object -Last 20)
            $failed += $shown
        }
    } finally {                         # (Ctrl+C too: no half a clip is left behind)
        $env:FFREPORT = $null
        Remove-Item -LiteralPath $said -Force -ErrorAction SilentlyContinue
        if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue }
    }
}
""
"$done converted ($([Math]::Round($bytes / 1MB)) MB), $skipped skipped, $($failed.Count) failed. They are in $Out"
if ($failed) {
    $failed | ForEach-Object { "  failed: $_" }
    Wait-Reader
    exit 1
}
