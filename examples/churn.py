import matplotlib.pyplot as plt

# Values computed at run time: the static parser reports this line instead of running it.
values = [row["count"] for row in load_rows()]  # noqa: F821
plt.bar(range(len(values)), values)
plt.ylabel("Count")
