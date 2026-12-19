# Which AI tools you used, and for what 
- Used Claude code to plan, ask, and write code. I just had one session with all context in it.

# Two places where the AI was wrong or you overrode it, and why
- Prompt 20: The diagram showed a keep-alive that wasn't actually running.  
The AI had relied on a Github Actions schedule that had never fired, and I noticed it.

- Prompt 9-10: It's own first design made ```event_id``` unique across all runs, which was wrong.  
It only came out because I asked for a review against every rule.


# One part of the code you wrote or rewrote yourself
- None, I asked Claude to fix since it had all the context.

