# LinkedIn post draft

I built AgentForge to explore what it takes to turn an AI-generated patch into something a developer can review with confidence.

AgentForge takes a maintenance ticket, asks for specification approval, makes a scoped change, and runs protected checks in Docker. The final patch can become a GitHub draft pull request after a second human approval.

The most useful finding came from a 30-trial comparison across one historical issue and nine synthetic tasks. Independent verification passed 28 times and 26 runs completed the workflow. Single-agent execution performed strongly on the scoped tasks, so I added adaptive routing that reserves planning and grounded review for higher-risk work.

The release includes a reproducible local demo and documents where the evidence stops, especially around hostile-code isolation and small benchmark samples.
