# Windows release signing

The reported block is **Smart App Control: publisher could not be verified**.
A clean antivirus scan does not establish publisher trust. Renaming an EXE,
recompressing it or using a self-signed certificate does not fix that requirement.

## Prerequisites on the build computer

- A code-signing certificate issued by a trusted certification authority, with its
  private key accessible through Windows CurrentUser/My (a hardware token or the
  provider's supported signing service may be required).
- Windows SDK SignTool. The recipient does not need the SDK or certificate installed.
- The issuer's RFC3161 HTTPS timestamp endpoint.

No signing certificate or SignTool was found during the current inspection. Do not
send private keys, token PINs, PFX passwords or API keys through chat or include them
in the submission. A cloud-signing service may require its own workflow rather
than the local certificate-store command below.

## Build using a certificate already installed by its owner

Run with the project Python 3.12 virtual environment. Replace the three placeholders
with the actual SDK path, certificate thumbprint and CA timestamp URL:

```powershell
.\.venv\Scripts\python.exe scripts/build_windows.py `
  --runtime tmp/python-3.12.10-embed-amd64.zip `
  --out FitTrack_Portable_Signed.exe --single-exe --compact `
  --sign-tool '<Windows SDK path>\signtool.exe' `
  --sign-thumbprint '<40 hexadecimal characters>' `
  --timestamp-url 'https://<your CA timestamp service>'
```

The builder signs and verifies the inner launcher before embedding it, then signs
and verifies the final EXE. A signing or verification failure stops the build.
It reads the certificate by thumbprint and never exports its private key.
It refuses to overwrite an existing output. Do not edit the EXE after signing.

## Release acceptance

1. Verify all applicable native components (EXE, DLL and PYD), not only the outer
   launcher. Some third-party libraries may remain unsigned and need an appropriate
   release/signing process under the publisher's control.
2. Run `scripts/verify_archive.py FitTrack_Portable_Signed.exe --offline`.
3. Scan the exact final release using updated Defender signatures.
4. Transfer the final build normally to a test Windows 11 machine with Smart App
   Control enabled. Test startup and image analysis. Do not disable security,
   remove download security markings, or add exclusions for this test.
5. Record the publisher, timestamp, SHA256 and observed result. A successful
   signature verification alone cannot guarantee acceptance on every device.

The unsigned folder edition is a separate alternative and is **not** certified as
Smart App Control compatible. Never describe it as a signed release.

Microsoft references:
- https://learn.microsoft.com/en-us/windows/apps/develop/smart-app-control/code-signing-for-smart-app-control
- https://learn.microsoft.com/en-us/windows/apps/develop/smart-app-control/test-your-app-with-smart-app-control
- https://www.microsoft.com/en-us/wdsi/filesubmission
