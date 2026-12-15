Feature: Back up and restore the managed folder

  Scenario: Restoring a backup brings back the managed folder as it was
    Given the user has a managed folder with an IWAD and their UZDoom settings
    When the user runs DoomDeck backup
    And the user loses their IWAD and changes their UZDoom settings
    And the user restores the backup archive
    Then the managed folder has the user's IWAD and UZDoom settings
    And the managed folder from before the restore is kept beside it

  Scenario: Backup refuses when there is no managed folder
    Given the user has no managed folder
    When the user tries to back up with DoomDeck
    Then DoomDeck stops with the error "Nothing to back up"
    And there is still no managed folder
    And no backup archive is written

  Scenario: Restoring when there is no managed folder only creates the restored folder
    Given the user has a managed folder with an IWAD and their UZDoom settings
    When the user runs DoomDeck backup
    And the user keeps the backup archive elsewhere and deletes the managed folder
    And the user restores the backup archive
    Then the managed folder has the user's IWAD and UZDoom settings
    And no managed folder from before the restore is kept beside it

  Scenario Outline: Restore refuses an unsafe backup archive
    Given the user has a managed folder with an IWAD and their UZDoom settings
    And a backup archive contains <unsafe content>
    When the user restores the backup archive
    Then DoomDeck refuses the backup archive because of "<reason>"
    And the managed folder is unchanged
    And nothing is written outside the managed folder

    Examples:
      | unsafe content                       | reason                          |
      | a file outside the managed folder    | Unsafe path in tar archive      |
      | an absolute file path                | Unsafe absolute path            |
      | a link to a file outside the managed folder | Unsafe link in tar archive |
      | a different managed folder           | Unexpected backup archive root  |
