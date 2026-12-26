// Every sign-in changes the browser's form key, so a page opened before a sign-in in another tab would be refused
// (403). Forms marked data-present-key send the key of this moment instead. Only forms that are right for whoever is
// signed in now are marked: what one person left open must not be sent in the name of the next.
// Over https the cookie has a name of its own (SecureCookiesMiddleware).
document.addEventListener('submit', function (event) {
  if (!event.target.matches('[data-present-key]')) return;
  var key = /(?:^|; )__Host-csrftoken=(\w+)/.exec(document.cookie) || /(?:^|; )csrftoken=(\w+)/.exec(document.cookie);
  if (key) event.target.elements.csrfmiddlewaretoken.value = key[1];
}, true);
