param([Int64]$WindowHandle, [ValidateSet('Checkpoint', 'Search')][string]$Journey)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$WindowHandle)
function Find-Control([string]$label, [string]$type, [bool]$focusable = $true) {
    $named = [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty, $label)
    $node = $root.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $named)
    if (!$node -or $node.Current.ControlType.ProgrammaticName -ne "ControlType.$type" -or ($focusable -and !$node.Current.IsKeyboardFocusable)) {
        throw "Missing accessible $type control '$label'."
    }
    return $node
}
if ($Journey -eq 'Search') {
    $details = (Find-Control 'Selected save details' 'Edit' $false).GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    if (!$details.Current.IsReadOnly -or $details.Current.Value -notlike '*copper bracket*') {
        throw 'The selected save was unavailable to the Windows reader.'
    }
    $query = (Find-Control 'Search saved items' 'Edit').GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    $query.SetValue('zirconium')
    $deadline = [DateTime]::UtcNow.AddSeconds(5)
    while ($details.Current.Value -ne 'No saves match.' -and [DateTime]::UtcNow -lt $deadline) {
        Start-Sleep -Milliseconds 30
    }
    if ($details.Current.Value -ne 'No saves match.') {
        throw 'The search did not update the accessible results.'
    }
    return
}
$project = Find-Control 'Project name' 'Edit'
$step = Find-Control 'Next action' 'Edit'
$save = Find-Control 'Save checkpoint' 'Button'
$projectValue = $project.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
$stepValue = $step.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
$projectValue.SetValue('Bench accessibility')
$stepValue.SetValue("Inspect the fit of the hinge.")
if ($projectValue.Current.Value -ne 'Bench accessibility' -or $stepValue.Current.Value -ne 'Inspect the fit of the hinge.') {
    throw 'Checkpoint fields did not return the new values.'
}
$save.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
