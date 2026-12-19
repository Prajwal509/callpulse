# Which AI tools you used, and for what 
- Used Claude code to plan, ask, and write code. I just had one session with all context in it.

# Two places where the AI was wrong or you overrode it, and why
- It put up the negative wait time as a bug.  
Basically, if ```call.answered``` has an earlier timestampt than ```call.queued```, the wait comes out negative and counts inside the SLA.  
I asked it to fix it since it was a single line change.
- It gave a really long ```DESIGN.md``` which I asked to trim it.

# One part of the code you wrote or rewrote yourself
- None, I asked Claude to fix since it has all the context.
