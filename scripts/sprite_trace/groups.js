function groupAnimations(entries) {
  const menu=$('action'), filter=$('category');
  const groups=['Actions','Transitions'].map(label=>{
    const group=document.createElement('optgroup');
    group.label=label;
    return group;
  });
  for (const [name,id] of entries)
    groups[Number(name.startsWith('Transition'))].append(new Option(name,id));
  for (const group of groups) {
    if (!group.children.length) continue;
    group.label+=' ('+group.children.length+')';
    menu.append(group);
    filter.add(new Option(group.label,group.label));
  }
  filter.hidden=filter.options.length<3;
  filter.onchange=()=>{
    const current=menu.value;
    menu.replaceChildren(...groups.filter(g=>g.children.length && (!filter.value || filter.value===g.label)));
    if ([...menu.options].some(o=>o.value===current)) menu.value=current;
    else menu.dispatchEvent(new Event('change'));
  };
}
