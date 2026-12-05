import matplotlib.pyplot as plt

quarters = ["Q1", "Q2", "Q3", "Q4"]
signups = [940, 955, 962, 980]
fig, ax = plt.subplots()
ax.bar(quarters, signups)
ax.set_ylim(930, 985)
ax.set_ylabel("Sign-ups")
ax.set_title("Sign-ups keep climbing")
plt.show()
