#!/bin/bash

sudo mkdir -p /etc/firefox/policies
sudo tee /etc/firefox/policies/policies.json >/dev/null <<EOD
{
    "policies": {
        "AutofillCreditCardEnabled": false,
        "PasswordManagerEnabled": false,

        "Homepage": {
            "StartPage": "previous-session",
            "Locked": true
        },
        "FirefoxHome": {
            "Stories": false,
            "SponsoredTopSites": false,
            "SponsoredStories": false,
            "Widgets": {
                "Enabled": false
            },
            "Locked": true
        },

        "SearchEngines": {
            "Default": "DuckDuckGo",
            "DefaultPrivate": "DuckDuckGo"
        },
        "DNSOverHTTPS": {
            "Enabled": false,
            "Locked": true
        },

        "ExtensionSettings": {
            "uBlock0@raymondhill.net": {
                "installation_mode": "normal_installed",
                "install_url": "https://addons.mozilla.org/firefox/downloads/latest/ublock-origin/latest.xpi"
            },
            "@testpilot-containers": {
                "installation_mode": "normal_installed",
                "install_url": "https://addons.mozilla.org/firefox/downloads/latest/multi-account-containers/latest.xpi"
            },
            "foxytab@eros.man": {
                "installation_mode": "normal_installed",
                "install_url": "https://addons.mozilla.org/firefox/downloads/latest/foxytab/latest.xpi"
            },
            "idcac-pub@guus.ninja": {
                "installation_mode": "normal_installed",
                "install_url": "https://addons.mozilla.org/firefox/downloads/latest/istilldontcareaboutcookies/latest.xpi"
            },
            "{c2c003ee-bd69-42a2-b0e9-6f34222cb046}": {
                "installation_mode": "normal_installed",
                "install_url": "https://addons.mozilla.org/firefox/downloads/latest/auto-tab-discard/latest.xpi"
            },
            "{f9335ca9-43f1-4cc1-b224-ac6469a5816b}": {
                "installation_mode": "normal_installed",
                "install_url": "https://addons.mozilla.org/firefox/downloads/latest/hide-shorts-permanently/latest.xpi"
            }
        },

        "3rdparty": {
            "Extensions": {
                "{c2c003ee-bd69-42a2-b0e9-6f34222cb046}": {
                    "notification.permission": true,
                    "number": 10,
                    "online": true,
                    "period": 3600,
                    "pinned": true,
                    "startup-unpinned": true
                }
            }
        },

        "Preferences": {
            "browser.tabs.insertRelatedAfterCurrent": false,
            "browser.ml.chat.provider": "https://chat.badjware.dev/?temporary-chat=true&model=browser-assistant",
            "browser.ml.chat.prompts.3": "{\"label\":\"Validate code snippet\", \"value\":\"Please validate the selected code snippet. Assume any HTML entities are represented as their corresponding characters in the actual code. Assume that this snippet is part of a larger codebase. Identify and report any mistakes, syntax errors, and potential improvements. Do not report correct or reasonable code. Please ask if you require more context.\",\"targeting\":\"contentType != 'page'\"}",
            "browser.ml.linkPreview.enabled": false,
            "browser.newtabpage.activity-stream.topSitesRows": 2,
            "browser.translations.neverTranslateLanguages": "fr",
            "sidebar.verticalTabs": true
        }
    }
}
EOD
