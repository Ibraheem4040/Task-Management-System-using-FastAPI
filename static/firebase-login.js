'use strict';

// Import the functions from the SDKs
import { initializeApp } from "https://www.gstatic.com/firebasejs/11.3.1/firebase-app.js";
import {getAuth, createUserWithEmailAndPassword, signInWithEmailAndPassword, signOut}  from "https://www.gstatic.com/firebasejs/11.3.1/firebase-auth.js";

// https://firebase.google.com/docs/web/setup#available-libraries

// my web app's Firebase configuration
const firebaseConfig = {
  apiKey: "AIzaSyAlm9AYEeas667KN6BEzy4EMwwiVtP9XZs",
  authDomain: "fastapi3.firebaseapp.com",
  projectId: "fastapi3",
  storageBucket: "fastapi3.firebasestorage.app",
  messagingSenderId: "42085686949",
  appId: "1:42085686949:web:d9a2292c5a00da827db74c"
};

window.addEventListener("load", function() {
  const app = initializeApp(firebaseConfig);
  const auth = getAuth(app);
  updateUI(document.cookie);
  console.log("hello world load");

  // signup for a new user to firebase
  document.getElementById("sign-up").addEventListener('click', function() { 
    const email = document.getElementById("email").value
    const password = document.getElementById("password").value

    createUserWithEmailAndPassword(auth, email, password)
    .then((userCredential) => {
      //we have a created user
      const user = userCredential.user;

      //get the id token for the user who just logged in and force a redirect to /
      user.getIdToken().then((token) => {
        document.cookie = "token=" + token + ";path=/; SameSite=Strict" ;
        window.location = "/";
      });

    })
    .catch((error) => {
      //signup that will drop to console
      console.log(error.code + error.message);

    })
  
  })
})


window.addEventListener("load", function() {
    const app = initializeApp(firebaseConfig);
    const auth = getAuth(app);
    updateUI(document.cookie);
    console.log("hello world load");

    // signup new user to firebase
    document.getElementById("sign-up").addEventListener("click", function() {
        const email = document.getElementById("email").value;
        const password = document.getElementById("password").value;

        createUserWithEmailAndPassword(auth, email, password)
        .then((userCredential) => {
            // we have a created user
            const user = userCredential.user;

            // get the id token who just logged in and force a redirect to /
            user.getIdToken().then((token) => {
                document.cookie = "token=" + token + ";path=/;SameSite=Strict";
                window.location = "/";
            });

        })
        .catch((error) => {
            // signup that we will drop to console
            console.log(error.code + error.message);
        });
    });

    // login user to firebase
    document.getElementById("login").addEventListener("click", function() {
      const email = document.getElementById("email").value;
      const password = document.getElementById("password").value;
    
      signInWithEmailAndPassword(auth, email, password)
      .then((userCredential) => {
          // signed in user
          const user = userCredential.user;
          console.log("logged in");
    
          // user who just logged in and force a redirect to /
          user.getIdToken().then((token) => {
              document.cookie = "token=" + token + ";path=/;SameSite=Strict";
              window.location = "/";
          });
    
      })
      .catch((error) => {
          // signup that we will drop to console
          console.log(error.code + error.message);
      });
  });
  
  // signout from firebase
  if (document.getElementById("sign-out"))
    document.getElementById("sign-out").addEventListener('click', function() {
      signOut(auth)
      .then((output) => {
          // remove the ID token & force a redirect to /
          document.cookie = "token=;path=/;SameSite=Strict";
          window.location = "/";
      });
    });
});



// update UI depending on if they are logged in or not
function updateUI(cookie) {
  var token = parseCookieToken(cookie);
  
  // logged in user, showing only the signout button
  if(token.length > 0) {
      document.getElementById("login-box").hidden = true;
      if(document.getElementById("sign-out")) document.getElementById("sign-out").hidden = false;
  } else {
      document.getElementById("login-box").hidden = false;
      if(document.getElementById("sign-out")) document.getElementById("sign-out").hidden = true;
  }
};

// take and will return value associated with it to the caller
function parseCookieToken(cookie) {
  // split the cookie by semi colon
  var strings = cookie.split(';');
  
  
  for (let i = 0; i < strings.length; i++) {
      
      var temp = strings[i].split('=');
      if(temp[0] == "token")
          return temp[1];
  }
  
  
  return "";
};