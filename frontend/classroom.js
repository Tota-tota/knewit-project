import { Editor } from '@tiptap/core';
import StarterKit from '@tiptap/starter-kit';
import CodeBlockLowlight from '@tiptap/extension-code-block-lowlight';
import { common, createLowlight } from 'lowlight';

const element = document.querySelector('#editor');
const status = document.querySelector('#save-state');
const toolbar = document.querySelector('#notes-toolbar');
const writable = document.body.dataset.teacher === '1' && document.body.dataset.status !== 'ended';
let version = 0;
let revision = 0;
let savedRevision = 0;
let pending = null;
let remote = null;
let socket;
let timer;
let loaded = false;
let blocked = false;
let baseKnown = false;
const empty = { type: 'doc', content: [{ type: 'paragraph' }] };
const editor = new Editor({
  element,
  editable: false,
  extensions: [
    StarterKit.configure({ codeBlock: false, blockquote: false, horizontalRule: false,
      link: false, underline: false, strike: false, trailingNode: false }),
    CodeBlockLowlight.configure({ lowlight: createLowlight(common), defaultLanguage: 'python' }),
  ],
  content: empty,
  onUpdate({editor: currentEditor}) {
    if (!writable || !currentEditor.isEditable) return;
    revision += 1;
    status.textContent = 'Есть изменения';
    clearTimeout(timer);
    timer = setTimeout(save, 800);
  },
});

function save() {
  if (!loaded || remote || pending || revision === savedRevision || !writable) return;
  if (socket?.readyState !== WebSocket.OPEN) return;
  pending = revision;
  socket.send(JSON.stringify({type: 'notes.save', version, content: editor.getJSON()}));
  status.textContent = 'Сохранение…';
}

function applyDocument(message) {
  version = message.version;
  editor.commands.setContent(message.content?.type === 'doc' ? message.content : empty, {emitUpdate: false});
  status.textContent = 'Сохранено';
}

function conflict(message) {
  if (remote && remote.version > message.version) return;
  remote = message;
  status.textContent = 'На сервере есть новая версия. Скопируйте локальные правки перед загрузкой.';
  const reload = toolbar?.querySelector('[data-command=reload]');
  if (reload) reload.hidden = false;
}

function connect() {
  if (blocked) return;
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  socket = new WebSocket(protocol + '//' + location.host + element.dataset.ws);
  socket.onmessage = ({data}) => {
    const message = JSON.parse(data);
    if (message.type === 'notes.snapshot') {
      loaded = true;
      editor.setEditable(writable && message.can_edit, false);
      if (!baseKnown || revision === savedRevision) applyDocument(message);
      else if (message.version !== version) conflict(message);
      else save();
      baseKnown = true;
    } else if (message.type === 'notes.updated' && message.version > version) {
      if (!writable || revision === savedRevision) applyDocument(message);
      else conflict(message);
    } else if (message.type === 'notes.saved' && pending !== null) {
      version = message.version;
      savedRevision = pending ?? savedRevision;
      pending = null;
      if (!remote) status.textContent = 'Сохранено';
      save();
    } else if (message.type === 'notes.conflict') {
      pending = null;
      conflict(message);
    } else if (message.type === 'notes.error') {
      pending = null;
      status.textContent = message.detail;
    }
  };
  socket.onclose = ({code}) => {
    loaded = false;
    pending = null;
    if (code === 4403 || code === 4404 || code === 4401) {
      blocked = true;
      editor.setEditable(false, false);
      editor.commands.setContent(empty, {emitUpdate: false});
      status.textContent = 'Доступ закрыт';
    } else {
      status.textContent = 'Восстановление связи с блокнотом…';
      setTimeout(connect, 2500);
    }
  };
}

toolbar?.addEventListener('click', async ({target}) => {
  const command = target.dataset.command;
  if (command === 'reload' && remote) {
    applyDocument(remote);
    remote = null;
    savedRevision = revision;
    target.hidden = true;
  } else if (command === 'copy') {
    const blocks = [...element.querySelectorAll('pre code')];
    const selected = window.getSelection()?.anchorNode?.parentElement?.closest('pre code');
    const code = (selected ? [selected] : blocks).map(block => block.textContent).join('\n\n');
    if (code) {
      try { await navigator.clipboard.writeText(code); status.textContent = 'Код скопирован'; }
      catch { status.textContent = 'Выделите код и скопируйте вручную'; }
    }
  } else if (editor.isEditable) {
    const chain = editor.chain().focus();
    const actions = {
      bold: () => chain.toggleBold(), italic: () => chain.toggleItalic(),
      heading: () => chain.toggleHeading({level: 2}), bullet: () => chain.toggleBulletList(),
      numbers: () => chain.toggleOrderedList(), undo: () => chain.undo(), redo: () => chain.redo(),
      code: () => chain.toggleCodeBlock({language: toolbar.querySelector('select').value}),
    };
    actions[command]?.().run();
  }
});

window.classroomNotesReady = async () => {
  save();
  for (let attempts = 0; pending && attempts < 20; attempts += 1) {
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  return revision === savedRevision;
};
connect();
