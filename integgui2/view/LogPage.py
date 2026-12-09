#
# E. Jeschke
#
import time
import threading


import os.path

from . import common
from . import Page
from .TextSource import TextSource


class NotePage(Page.ButtonPage, Page.TextPage):

    def __init__(self, frame, name, title):
        super().__init__(frame, name, title)

        # How many lines should we keep in this buffer beyond which
        # we cull from the top.  A value of 0 disables auto-culling.
        self.logsize = 0

        # Whether to automatically scroll the text widget when data
        # is appended to the bottom of the buffer programatically.
        self.autoscroll = True

        self.lock = threading.RLock()

        tw = TextSource()
        self.tw = tw

        self.content.add_widget(tw, stretch=1)

        tw.set_editable(False)
        tw.set_wrap(False)
        # TODO: set margins
        #tw.set_border_width(4)

        menu = self.add_pulldownmenu("Page")

        item = menu.add_name("Save as ...")
        item.add_callback("activated", lambda w: self.save_log_as())

        item = menu.add_name("Save selection as ...")
        item.add_callback("activated", lambda w: self.save_log_selection_as())

        item = menu.add_name("Close")
        item.add_callback("activated", lambda w: self.close())
        self.menu_close = item

    def set_editable(self, value):
        self.tw.set_editable(value)

    def set_logsize(self, size):
        """(size) should be an integer value indicating number of
        lines.  Setting to 0 will disable any culling of old lines.
        """
        self.logsize = size

    def set_autoscroll(self, onoff):
        self.autoscroll = onoff

    def addtag(self, name, **properties):
        try:
            self.tw.create_tag(name, **properties)
        except BaseException:
            # tag may already exist--that's ok
            pass

    def clear(self):
        start, end = self.tw.get_ref_bounds()
        self.tw.delete_range(start, end)

    def _cull(self):
        if self.logsize:
            end = self.tw.get_ref_end()
            excess_lines = end.get_line() - self.logsize
            if excess_lines > 0:
                bitr1 = self.tw.get_ref_start()
                bitr2 = bitr1.copy()
                bitr2.set_line(excess_lines)
                self.tw.delete_range(bitr1, bitr2)

    def append(self, data, tags):
        end = self.tw.get_ref_end()
        if not tags:
            tags = ['normal']

        try:
            self.tw.insert_text(end, data, tags=tags)

        except Exception as e:
            tags = ['error']
            data = "--DATA COULD NOT BE INSERTED--: %s" % (str(e))
            self.tw.insert_text(end, data, tags=tags)

        # Remove some old log lines if necessary
        self._cull()

        # Auto scroll to end of buffer
        if self.autoscroll:
            end = self.tw.get_ref_end()
            self.tw.scroll_to_ref(end)

    def save_log_as(self):
        homedir = os.path.join(os.environ['HOME'], 'Procedure')
        filename = time.strftime("%Y%m%d-%H:%M:%S") + (
            '-%s.txt' % self.name)

        common.view.popup_save("Save buffer", self._savefile,
                               homedir, filename=filename)

    def save_log_selection_as(self):
        homedir = os.path.join(os.environ['HOME'], 'Procedure')
        filename = time.strftime("%Y%m%d-%H:%M:%S") + (
            '-%s.txt' % self.name)
        return self.save_selection_as(homedir, filename)


class LogPage(NotePage):

    def __init__(self, frame, name, title):
        super().__init__(frame, name, title)

        # interval between checking for log file updates (sec)
        self.poll_interval = 0.5
        self.poll_timer = None
        self.file = None
        # bytes after the last newline, held until the line is complete
        self._partial = b''

        self.set_logsize(5000)
        # generous estimate of a log line's length in bytes, used to find
        # roughly the last logsize lines of a log file without reading it all
        self.max_line_bytes = 400

        # add standard decorative tags
        for tag, bnch in common.log_tags:
            properties = {}
            properties.update(bnch)
            self.addtag(tag, **properties)

        # This is a table of regex, tag tuples used to do
        # auto coloring of log entries
        self.regexes = []

    def clear_regexes(self):
        self.regexes = []

    def add_regex(self, regex, tags):
        self.regexes.append((regex, tags))

    def add_regexes(self, tuples):
        for tup in tuples:
            self.add_regex(*tup)

    def load(self, filepath):
        self.filepath = filepath
        # Binary mode: a text-mode file cannot seek relative to its end,
        # which used to make us read (and insert) the entire log file.
        self.file = open(self.filepath, 'rb')
        self.file.seek(0, 2)
        size = self.file.tell()
        start = 0
        if self.logsize:
            # logsize is in lines; back up far enough to cover that many
            # lines of a typical log, then trim to logsize lines below
            start = max(0, size - self.logsize * self.max_line_bytes)
        self.file.seek(start)
        data = self.file.read()
        if start > 0:
            # drop the partial first line
            idx = data.find(b'\n')
            data = data[idx + 1:] if idx >= 0 else b''
        self.size = self.file.tell()
        self._partial = b''
        self.push_lines(self._complete_lines(data), max_lines=self.logsize)

        # follow the file as it grows
        if self.poll_timer is None:
            self.poll_timer = common.view.make_timer()
            self.poll_timer.add_callback('expired', lambda t: self.poll())
        self.poll_timer.start(self.poll_interval)

    def close(self):
        if self.poll_timer is not None:
            try:
                self.poll_timer.stop()
            except Exception:
                pass
            self.poll_timer = None
        try:
            self.file.close()
        except BaseException:
            pass

        super().close()

    def _complete_lines(self, data):
        """Return the complete lines in (data) as text, holding back any
        trailing partial line (the writer may be part way through it)
        until a later read completes it.
        """
        data = self._partial + data
        idx = data.rfind(b'\n')
        if idx < 0:
            self._partial = data
            return ''
        self._partial = data[idx + 1:]
        return data[:idx + 1].decode('utf-8', errors='replace')

    def _rotated(self):
        """True if the log at our path is no longer the file we have
        open (it was rotated or recreated), or it was truncated.
        """
        try:
            st = os.stat(self.filepath)
        except OSError:
            # rotated away and not recreated yet: keep the old file
            return False
        fst = os.fstat(self.file.fileno())
        return ((st.st_ino, st.st_dev) != (fst.st_ino, fst.st_dev) or
                st.st_size < self.size)

    def _get_tags(self, line):
        # set tags according to content of message
        for (regex, tags) in self.regexes:
            if regex.match(line):
                return tags
        return []

    def push(self, msgstr):
        self.append(msgstr + '\n', self._get_tags(msgstr))

    def push_lines(self, data, max_lines=0):
        """Append the lines in (data), coloring each by the regexes.

        Consecutive lines that get the same tags are inserted with a
        single insert, so a large chunk of log costs a handful of widget
        updates rather than one (plus a cull and a scroll) per line.
        """
        lines = data.split('\n')
        if len(lines) > 0 and lines[-1] == '':
            # trailing newline: no partial line after it
            lines.pop()
        if max_lines:
            lines = lines[-max_lines:]

        with self.lock:
            run, run_tags = [], None
            for line in lines:
                tags = self._get_tags(line)
                if run and tags != run_tags:
                    self.append(''.join(run), run_tags)
                    run = []
                run_tags = tags
                run.append(line + '\n')
            if run:
                self.append(''.join(run), run_tags)

    def poll(self):
        if self.closed:
            return

        try:
            data = self.file.read()
            self.size = self.size + len(data)
            if len(data) > 0:
                self.push_lines(self._complete_lines(data))

            if self._rotated():
                # finish with the old file above, then start on the new
                # one from its beginning
                self.file.close()
                self.file = open(self.filepath, 'rb')
                self.size = 0
                self._partial = b''

        except IOError as e:
            common.view.logger.debug("error polling log '%s': %s" % (
                self.filepath, str(e)))

        if not self.closed and self.poll_timer is not None:
            self.poll_timer.start(self.poll_interval)


class MonLogPage(LogPage):

    def add2log(self, logdict):
        #self.tw.scroll_mark_onscreen(self.mark)

        data = logdict['msgstr']

        if len(data) > 0:
            # (skip empty lines, as before)
            self.push_lines('\n'.join(line for line in data.split('\n')
                                       if len(line) > 0))
