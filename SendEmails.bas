Attribute VB_Name = "SendEmails"
' ============================================================
' Macro: SendSeSoEmails
' Description: Sends individual emails to each recipient in
'              column A, substituting column B value for XX
'              in the email body.
'
' SETUP:
'   - Column A: Email addresses (starting from row 2, row 1 = header)
'   - Column B: The number/value to substitute for XX
'   - Requires Microsoft Outlook to be installed and configured
'
' HOW TO USE:
'   1. Open your Excel file
'   2. Press Alt + F11 to open the VBA editor
'   3. Go to Insert > Module
'   4. Paste this entire code into the module
'   5. Press F5 or run SendSeSoEmails
' ============================================================

Sub SendSeSoEmails()

    Dim outlookApp As Object
    Dim outlookMail As Object
    Dim ws As Worksheet
    Dim lastRow As Long
    Dim i As Long
    Dim recipientEmail As String
    Dim xxValue As String
    Dim emailBody As String
    Dim emailSubject As String
    Dim sentCount As Long
    Dim skippedCount As Long

    ' Email subject line
    emailSubject = "Survey SeSo - Smartsheet"

    ' Template body (XX will be replaced with the value from column B)
    Const EMAIL_TEMPLATE As String = "Buenas tardes! Por favor, recuerda rellenar lo que podr" & Chr(237) & "as conseguir de SeSo en el survey link de smartsheet. Necesitamos estos datos y para saber tu capacidad de SeSo para poder cubrir la necesidad de demanda correctamente. " & Chr(191) & "Podr" & Chr(237) & "as conseguir XX SeSo?"

    ' Use the active sheet
    Set ws = ActiveSheet

    ' Find the last row with data in column A
    lastRow = ws.Cells(ws.Rows.Count, "A").End(xlUp).Row

    If lastRow < 2 Then
        MsgBox "No data found. Make sure emails are in column A starting from row 2.", vbExclamation
        Exit Sub
    End If

    ' Initialize Outlook
    On Error Resume Next
    Set outlookApp = GetObject(, "Outlook.Application")
    If outlookApp Is Nothing Then
        Set outlookApp = CreateObject("Outlook.Application")
    End If
    On Error GoTo 0

    If outlookApp Is Nothing Then
        MsgBox "Could not open Outlook. Please make sure Outlook is installed and configured.", vbCritical
        Exit Sub
    End If

    sentCount = 0
    skippedCount = 0

    ' Loop through each row starting from row 2 (row 1 = header)
    For i = 2 To lastRow

        recipientEmail = Trim(ws.Cells(i, "A").Value)
        xxValue = Trim(ws.Cells(i, "B").Value)

        ' Skip empty rows
        If recipientEmail = "" Or xxValue = "" Then
            skippedCount = skippedCount + 1
            GoTo NextRow
        End If

        ' Replace XX with the value from column B
        emailBody = Replace(EMAIL_TEMPLATE, "XX", xxValue)

        ' Create and send the email
        On Error GoTo EmailError
        Set outlookMail = outlookApp.CreateItem(0) ' 0 = olMailItem

        With outlookMail
            .To = recipientEmail
            .Subject = emailSubject
            .Body = emailBody
            .Display
        End With

        Set outlookMail = Nothing
        sentCount = sentCount + 1
        On Error GoTo 0

        GoTo NextRow

EmailError:
        MsgBox "Error sending email to: " & recipientEmail & Chr(13) & "Error: " & Err.Description, vbExclamation
        On Error GoTo 0
        skippedCount = skippedCount + 1

NextRow:
    Next i

    ' Summary message
    MsgBox "Done!" & Chr(13) & Chr(13) & _
           "Emails sent: " & sentCount & Chr(13) & _
           "Skipped (empty or error): " & skippedCount, vbInformation

    ' Clean up
    Set outlookMail = Nothing
    Set outlookApp = Nothing
    Set ws = Nothing

End Sub
