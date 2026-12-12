1. **Inbound voice greeting:** customer starts with “Hi”; Asha greets and asks what property they need.
2. **Outbound voice follow-up:** Asha opens with the saved customer name and asks whether it is a good time.
3. **Name extraction:** customer says “My name is Priya”; name is stored.
4. **Short contextual answer:** after asking for a name, customer replies only “Priya”; name is stored.
5. **Budget extraction:** customer says “Around 55 lakhs”; budget is stored as ₹5,500,000.
6. **Requirement extraction:** customer asks for a “2 BHK apartment”; requirement is stored.
7. **Interest qualification:** customer says they are ready to buy soon; interest becomes high.
8. **Callback scheduling:** customer says “Tomorrow at 5 PM”; callback preference is stored.
9. **Language switch:** customer asks to continue in Tamil; agent responds in Tamil.
10. **Mid-call requirement change:** customer changes from 2 BHK apartment to a villa; agent acknowledges and updates the requirement after clarification.
11. **Contradictory budget:** customer first says 50 lakhs and later says 70 lakhs; agent asks which is correct before overwriting.
12. **Unrelated question:** customer asks about office location; agent answers only if configured/known, avoids inventing details, then resumes qualification.
13. **Interruption:** customer speaks while Asha is speaking; browser TTS is cancelled and the latest customer turn is handled.
14. **Silence and recovery:** customer stays silent; agent prompts again and marks the call failed after repeated silence.
15. **WhatsApp continuity:** customer sends a WhatsApp message, receives an AI reply, and a later message reuses saved customer context and qualification data.