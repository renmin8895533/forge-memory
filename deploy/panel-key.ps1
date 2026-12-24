# Windows DPAPI protects the per-user login key. Only a verifier is transferred over SSH.
param(
    [ValidateSet('Init','Open','Rotate')][string]$Mode='Open',
    [string]$Origin,
    [string]$Target,
    [ValidateRange(1,65535)][int]$Port=32,
    [string]$IdentityFile
)
$ErrorActionPreference='Stop'
$folder=Join-Path $HOME '.forge-memory'
$file=Join-Path $folder 'panel-login.json'
if($Mode -ne 'Open') {
    if ($Origin -notmatch '^https://[a-z0-9][a-z0-9.-]+(:[0-9]{1,5})?$' -or $Target -notmatch '^[a-zA-Z0-9_]+@[a-zA-Z0-9.][a-zA-Z0-9.-]*$') {
        throw 'Provide -Origin https://host[:port] and -Target user@host'
    }
    if($Mode -eq 'Init' -and (Test-Path -LiteralPath $file)){throw 'Already configured. Open or explicitly rotate.'}
    $null=New-Item -ItemType Directory -Path $folder -Force
    $raw=New-Object byte[] 24
    $rng=[Security.Cryptography.RandomNumberGenerator]::Create()
    try {$rng.GetBytes($raw)} finally {$rng.Dispose()}
    $key=[Convert]::ToBase64String($raw).Replace('/','_').Replace('+','-')
    $sha=[Security.Cryptography.SHA256]::Create()
    try {$hash=[BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($key))).Replace('-','').ToLowerInvariant()} finally {$sha.Dispose()}
    $data=@{Origin=$Origin;Encrypted=(ConvertTo-SecureString $key -AsPlainText -Force | ConvertFrom-SecureString)}
    $temp="$file.$([Guid]::NewGuid().ToString('N')).new"
    $data|ConvertTo-Json|Set-Content -LiteralPath $temp -Encoding ascii
    $sshArgs=@('-o','StrictHostKeyChecking=yes','-o','BatchMode=yes','-p',"$Port")
    if($IdentityFile){$sshArgs+=@('-i',(Resolve-Path -LiteralPath $IdentityFile).Path)}
    $remote='set -eu; cd /opt/forge-memory; umask 077; '
    if($Mode -eq 'Init'){$remote+='test ! -e panel.env; '}
    $remote+='tr -d "\r" >panel.env.new; test "$(wc -l <panel.env.new)" -eq 2; mv panel.env.new panel.env'
    @("PANEL_ORIGIN=$Origin","PANEL_LOGIN_SHA256=$hash") | ssh.exe @sshArgs $Target $remote
    if($LASTEXITCODE){throw "SSH failed. Encrypted recovery file retained at $temp"}
    if(Test-Path -LiteralPath $file){Copy-Item -LiteralPath $file -Destination "$file.$(Get-Date -Format yyyyMMddHHmmss).bak"}
    Move-Item -LiteralPath $temp -Destination $file -Force
    Write-Output "Login key protected by Windows DPAPI in $file"
    return
}
$data=Get-Content -LiteralPath $file -Raw | ConvertFrom-Json
if($data.Origin -notmatch '^https://[a-z0-9][a-z0-9.-]+(:[0-9]{1,5})?$'){throw 'Unexpected panel origin'}
Add-Type -AssemblyName System.Windows.Forms
[Windows.Forms.Application]::EnableVisualStyles()
$form=New-Object Windows.Forms.Form
$form.Text='Forge Memory'
$form.Size=New-Object Drawing.Size(455,205)
$form.StartPosition='CenterScreen'
$form.FormBorderStyle='FixedDialog'
$form.MaximizeBox=$false
$form.Font=New-Object Drawing.Font('Microsoft YaHei UI',10)
$label=New-Object Windows.Forms.Label
$label.Text=$data.Origin+'/forge/'
$label.SetBounds(16,16,396,28)
$box=New-Object Windows.Forms.TextBox
$box.SetBounds(16,50,402,32)
$box.ReadOnly=$true
$box.UseSystemPasswordChar=$true
$secure=ConvertTo-SecureString $data.Encrypted
$box.Text=([Net.NetworkCredential]::new('',$secure)).Password
$show=New-Object Windows.Forms.Button
$show.SetBounds(16,102,122,36)
$show.Text='显示 / 隐藏'
$show.Add_Click({$box.UseSystemPasswordChar = !$box.UseSystemPasswordChar})
$copy=New-Object Windows.Forms.Button
$copy.SetBounds(149,102,115,36)
$copy.Text='复制密钥'
$copy.Add_Click({[Windows.Forms.Clipboard]::SetText($box.Text);$copy.Text='已复制'})
$open=New-Object Windows.Forms.Button
$open.SetBounds(275,102,143,36)
$open.Text='打开面板'
$open.Add_Click({Start-Process -FilePath $label.Text})
$form.Controls.AddRange(@($label,$box,$show,$copy,$open))
try {[void]$form.ShowDialog()}finally{$form.Dispose();$secure.Dispose()}
