---
source: sec-88
source_url: https://github.com/h0tak88r/Sec-88
source_path: programming/python/python-tips.md
license: unknown (see source repo)
ingested_at: 2026-11-10
vuln_class: programming
node_type: kb
---

# Python Tips

* Simple Python server

```python
python3 -m http.server -p 3000
```

* use dir() to know what available methods and attributes for lists and dictionaries,...etc

> In Python, the `dir()` function is used to get a list of names in the current local scope or the attributes of an object. When you use `dir()` on a built-in object like a list or dictionary, it will show you the available methods and attributes for that objec

```python
# Create a list
my_list = [1, 2, 3, 4, 5]

# Use dir() to see available methods and attributes for the list
print(dir(my_list))
```
