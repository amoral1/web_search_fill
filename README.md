# Website search agent

In a Codespace terminal, from this folder:

    bash setup.sh
    source .venv/bin/activate
    python agent.py "https://some-dealershiporwebsite.com"

Or edit the `url = ...` variable near the top of `agent.py` and run `python agent.py`.
Add `--submit` to also fill/submit the inquiry form with the test lead of "- First name: Test
- Last name: Lead
- Phone: 847-654-3210
- Email: test@gmail.com
- ZIP code, if required: the dealership’s ZIP code".
