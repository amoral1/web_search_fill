# Website search agent

In a Codespace terminal, from this folder:

   ` bash setup.sh `

   ` source .venv/bin/activate `

    ` python agent.py --url "https://some-dealershiporwebsite.com" --submit `


    (Fill in the url quotes "" with website.)

### Overview
You will see markdown/plain-text stripped receipts as headers and blurbs found on the web page browsing and URL artifacts of images on a site. Finally, you will receive a confirmation of  whether there was a confirmation keyword found in response to the submission such as "accepted, confirmed, received, etc.", or in the case of no keyword found, you will get the note about that. The submission reconciles the zipcode by searching the page body text for standard US postal patterns and also checks any box.  

### Inquiry Submission
The `--submit` fills and submits an inquiry form with the test lead of "
- First name: Test
- Last name: Lead
- Phone: 847-654-3210
- Email: test@gmail.com
- ZIP code, if required: the dealership’s ZIP code".

If you do not append `--submit`, it will not write and post the inquiry, nor click into the details page of a **more recent** inventory in stock-- which takes years of models' found in descriptions, into consideration. So we will treat this as the full autonomous step. 

## Hybrid Browsing with Stealth fallback Implementation
I used astonmartinchicago.com as a guiding light for the stealthing of this, as I was receiving blocks earlier based on the codespace application interaction, and then designed the fallbacks with use of spoofing a web fingerprint i.e. an implementation using Chromium, but another site (highqualityonline.com) easily completed the handshake and allowed the indexing into almost immediately. The later experiment with the more robust site allowed for a more robust solution, with a BeautifulSoup JavaScript extraction, added to handle Dealer.com sites where I had trouble with obtaining a car listing/details as their inquiry page is separate. This is still an issue for the details page. 
