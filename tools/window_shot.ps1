# Screenshot one window by its exact title: the window's own pixels (PrintWindow), never
# whatever is on screen, so it works with the window behind others and can't capture
# anything else that's open.
#
#   powershell -File tools\window_shot.ps1 -ProcessId $p.Id -Out shot.png -Width 968
#   powershell -File tools\window_shot.ps1 -Title "Magic Moire Studio" -Out shot.png
# Give -ProcessId for a copy you started yourself: the user may have the app open too, under the
# same title. A one-file exe is two processes; either one's id works.
param(
    [string]$Title = "Magic Moire Studio",
    [int]$ProcessId = 0,                 # the copy you started (it or its child process owns the window)
    [Parameter(Mandatory = $true)][string]$Out,
    [int]$Width = 0                      # scale to this width (0: full size)
)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public static class WindowShot {
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out Rect r);
  public struct Rect { public int L, T, R, B; }
}
"@
$windows = @(Get-Process | Where-Object { $_.MainWindowTitle -ceq $Title })
if ($ProcessId) {
    $kids = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$ProcessId" | ForEach-Object { [int]$_.ProcessId })
    $windows = @($windows | Where-Object { $_.Id -eq $ProcessId -or $kids -contains $_.Id })
}
if ($windows.Count -eq 0) { throw "No window titled '$Title'" + $(if ($ProcessId) { " in process $ProcessId" } else { "" }) + "." }
if ($windows.Count -gt 1) { throw "$($windows.Count) windows titled '$Title' (processes $($windows.Id -join ', ')); close the others." }
$h = $windows[0].MainWindowHandle
$r = New-Object WindowShot+Rect
[void][WindowShot]::GetWindowRect($h, [ref]$r)
$bmp = New-Object System.Drawing.Bitmap ($r.R - $r.L), ($r.B - $r.T)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$dc = $g.GetHdc()
$ok = [WindowShot]::PrintWindow($h, $dc, 2)      # 2 = PW_RENDERFULLCONTENT: includes the web view's GPU content
$g.ReleaseHdc($dc); $g.Dispose()
if (-not $ok) { throw "PrintWindow failed for '$Title'." }
if ($Width -gt 0 -and $Width -lt $bmp.Width) {
    $bmp = New-Object System.Drawing.Bitmap $bmp, $Width, ([int]($bmp.Height * $Width / $bmp.Width))
}
$bmp.Save([IO.Path]::GetFullPath($Out), [System.Drawing.Imaging.ImageFormat]::Png)
"Saved $Out ($($bmp.Width) x $($bmp.Height)) of window '$Title' (process $($windows[0].Id))"
