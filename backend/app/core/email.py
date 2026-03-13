import os
import aiosmtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from dotenv import load_dotenv

load_dotenv()

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
SMTP_FROM = os.getenv("SMTP_FROM", SMTP_USER)


async def send_otp_email(to_email: str, otp: str) -> dict:
    try:
        html = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
          <div style="background: linear-gradient(135deg, #dc2626 0%, #991b1b 100%); padding: 30px; border-radius: 10px 10px 0 0; text-align: center;">
            <h1 style="color: white; margin: 0;">Zeon</h1>
          </div>
          <div style="background: #ffffff; padding: 40px; border: 1px solid #e0e0e0; border-top: none; border-radius: 0 0 10px 10px;">
            <h2 style="color: #333; margin-top: 0;">Your OTP Code</h2>
            <p style="color: #666; font-size: 16px; line-height: 1.6;">
              Use the following OTP to complete your authentication:
            </p>
            <div style="background: #f8f9fa; border: 2px dashed #dc2626; border-radius: 8px; padding: 20px; text-align: center; margin: 30px 0;">
              <span style="font-size: 32px; font-weight: bold; color: #dc2626; letter-spacing: 8px;">{otp}</span>
            </div>
            <p style="color: #999; font-size: 14px; line-height: 1.6;">
              This OTP will expire in 10 minutes. If you did not request this code, please ignore this email.
            </p>
          </div>
        </div>
        """

        msg = MIMEMultipart("alternative")
        msg["Subject"] = "Your OTP Code for Zeon"
        msg["From"] = SMTP_FROM
        msg["To"] = to_email
        msg.attach(MIMEText(html, "html"))

        await aiosmtplib.send(
            msg,
            hostname=SMTP_HOST,
            port=SMTP_PORT,
            username=SMTP_USER,
            password=SMTP_PASS,
            start_tls=True,
        )

        print(f"OTP email sent to {to_email}")
        return {"success": True}

    except Exception as e:
        print(f"Error sending email: {e}")
        return {"success": False, "error": str(e)}
