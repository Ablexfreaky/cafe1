FOOD ORDERING APP

START
1. Install Python 3.9 or newer (python.org). Nothing else to install.
2. In this folder run:   python kitchen.py      (Windows: double-click start.bat)
3. The first run prints the admin and chef passwords and saves them in data/first_passwords.txt.
   Change them in Admin > Passwords, then delete that file.

PAGES
Customer  http://localhost:8000/
Chef      http://localhost:8000/chef
Admin     http://localhost:8000/admin

Other phones on the same Wi-Fi: use the computer's IP address, for example http://192.168.1.10:8000/

BEFORE TAKING ORDERS
- Admin > Payments & delivery: enter your account names and numbers. A method cannot be
  used until it has a number.
- Admin > Payments & delivery: check the map centre is on your part of Shire.
- Admin > Page and Foods: set your name, pictures and real prices (the starting foods are samples).

PAYMENTS
The app does NOT check money automatically. The customer pays in their own bank app and types the
transaction reference. You check it in your account, then press "Money received".
A screenshot or reference alone does not prove payment.

PUTTING IT ON VERCEL
1. vercel.com > sign in with GitHub > Add New > Project > import this repository.
   Framework Preset: Other. Under Environment Variables add ADMIN_PASSWORD and CHEF_PASSWORD
   (8 or more characters each). Press Deploy.
2. In the project: Storage > Create Database > Neon (Postgres) > Connect to this project.
   This adds DATABASE_URL.
3. Deployments > latest > Redeploy.
Pages: https://YOUR-PROJECT.vercel.app/  /chef  /admin
Vercel's free Hobby plan is for non-commercial use; a business needs a paid plan.
