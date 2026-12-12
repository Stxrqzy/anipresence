(() => {
  const input = document.getElementById("search");
  const topics = [...document.querySelectorAll("[data-topic]")];
  const index = topics.map(node => ({node, text: node.textContent.toLocaleLowerCase()}));
  function search() {
    const terms = input.value.trim().toLocaleLowerCase().slice(0, 200).split(/\s+/).filter(Boolean);
    let visible = 0;
    for (const entry of index) {
      const match = terms.every(term => entry.text.includes(term));
      entry.node.hidden = !match;
      const link = document.querySelector(`[data-link="${entry.node.id}"]`);
      if (link) link.hidden = !match;
      visible += Number(match);
    }
    document.getElementById("results").textContent = `${visible} of ${topics.length} topics`;
    document.getElementById("empty").hidden = visible > 0;
  }
  input.addEventListener("input", search);
  document.addEventListener("keydown", event => {
    if (event.key === "/" && document.activeElement !== input && !event.ctrlKey && !event.metaKey) {
      event.preventDefault(); input.focus();
    }
    if (event.key === "Escape" && document.activeElement === input) {
      input.value = ""; search();
    }
  });
  search();
})();
