# Privacy

!!! warning "Draft"
    This is a working draft written before anything is built. It is not legal
    advice and must be reviewed before WFHeaven accepts real users.

WFHeaven handles CVs, which contain personal data. Because it's run from
the EU, the General Data Protection Regulation (GDPR) applies.

## What's stored

| Data | Why | How long |
| --- | --- | --- |
| Email address | To send your daily picks | Until you delete your account |
| CV file | To build your profile | Deleted after your profile is created |
| Profile (roles, skills, languages) | To match jobs | Until you delete your account |
| Preferences | To filter jobs | Until you delete your account |
| Jobs sent to you, as SHA-256 hashes of their IDs | To avoid sending them twice | 60 days |

## What's shared

Your CV text and profile are sent to an AI provider to build your profile and
rank jobs. They aren't sold or shared with employers.

Your email address and the content of each daily email go to
[Resend](https://resend.com), which delivers the email.

## Your choices

- **Unsubscribe** from every email with one click.
- **Delete your data** from your account page. Deletion removes everything in
  the table above.
- **Download your data** as a file.

## Open items

- [ ] Name the AI provider and link the AI and email providers' data terms
- [ ] Confirm the AI provider doesn't train on submitted data
- [ ] Decide the legal basis for processing (likely consent)
- [ ] Add a contact address for privacy requests
