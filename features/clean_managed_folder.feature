Feature: Clean the managed folder

  Scenario: Clean without confirmation moves the managed folder aside
    Given the user has a managed folder with an IWAD and their UZDoom settings
    When the user runs DoomDeck clean
    Then the managed folder is gone from its usual place
    And the managed folder is kept beside it with the user's IWAD and UZDoom settings

  Scenario: Clean with --yes-delete deletes the managed folder after an external backup
    Given the user has a managed folder with an IWAD and their UZDoom settings
    When the user runs DoomDeck clean with --yes-delete
    Then the managed folder is gone from its usual place
    And no copy of the managed folder is kept beside it
    And a backup archive of the managed folder is kept outside it
    When the user restores the backup archive
    Then the managed folder has the user's IWAD and UZDoom settings

  Scenario: Clean does nothing when there is no managed folder
    Given the user has no managed folder
    When the user runs DoomDeck clean with --yes-delete
    Then DoomDeck reports "Nothing to clean"
    And there is still no managed folder
    And no backup archive is written
