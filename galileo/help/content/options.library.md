<!-- order: 97 -->
# Library settings

Settings for the Library: where your images are kept, compression, calibration and downloading from smart telescopes. They are grouped on tabs: **General**, **Cloud Sync**, **Calibration**, **Processing** and **Smart Telescopes**. Each change is saved as you make it; **Reset to Defaults** puts the standard values back.

## General Settings

Where your files are and how they are handled.

## Source Path

The *incoming* folder: where new FITS (and XISF) files wait to be imported. **Load New** on the Library › Images screen imports from here. Until you choose a folder, this defaults to `REPOSITORY.incoming` in your home folder, which Galileo creates for you.

## Repository Path

The folder where the Library keeps your organised image files. Galileo creates its folder structure here. Until you choose a folder, this defaults to `REPOSITORY` in your home folder, which Galileo creates for you, so Auto-Save to Library on the Imaging screen works out of the box.

## Temporary Files Folder

Where Galileo puts scratch files, such as frames waiting to be filed. Leave empty to use your system's temporary folder.

## Browse

Chooses a folder or file with a file dialog.

## Refresh on Startup

Carried over from the original AstroFiler settings and saved with the rest, but Galileo does not currently act on it — it has no effect yet.

## Save Modified Headers

When ticked, any change Galileo makes to a frame's header information is also written back into the FITS file itself.

## Reset to Defaults

Puts every setting on every tab back to its standard value and saves, after asking you to confirm. This clears the folders and the saved SFTP password.

## FITS Compression

Lossless compression of FITS files to save disk space.

## Enable Compression

Automatically compresses new FITS files with lossless compression. Off by default.

## Algorithm

The compression method. Only FITS gzip level 2 is offered, which is compatible with programs such as Siril and gives the best results on floating-point data.

## Compression Level

From 1 (fastest) to 9 (smallest files). 6 is a good balance.

## Verify Compression

Checks each compressed file to confirm it matches the original, so no data is ever lost. Recommended.

## Minimum File Size

Files smaller than this many bytes are not compressed.

## External Tools

Programs Galileo launches for you.

## FITS Viewer

The program used to open frames when you double-click them or choose View. On macOS choose the application itself (e.g. `/Applications/Tenmon.app`). Leave empty to use your system's default; on macOS, if Tenmon is installed in `/Applications` or `~/Applications` it is used in preference to the system default for `.fits` files (which is often an image editor such as GIMP).

## Suppress Warnings

Which confirmation messages to skip.

## Suppress Delete Warnings

When ticked, deleting a file no longer asks you to confirm, and the "File Soft-Deleted" notice that follows a delete is not shown either.

## Cloud Sync
<!-- deferred: cloud_sync -->

Back up the Library to the cloud.

## Cloud Vendor
<!-- deferred: cloud_sync -->

The cloud service. Google Cloud Storage is supported.

## Bucket URL
<!-- deferred: cloud_sync -->

The name of your Google Cloud Storage bucket, such as galileo-repository. Create one in the Google Cloud Console (Cloud Storage › Buckets › Create). Bucket names must be unique across all of Google Cloud.

## Auth File
<!-- deferred: cloud_sync -->

The Google Cloud service-account key file (JSON) that lets Galileo use the bucket. Create a Service Account in the Cloud Console, give it the *Storage Object Admin* role, and download a JSON key.

## Sync Profile
<!-- deferred: cloud_sync -->

How files are shared between your computer and the cloud: **Complete Sync** keeps all files in both places; **Backup Only** uploads everything but never downloads missing files; **On Demand** downloads files only when needed.

## Auto-cleanup Backed Files
<!-- deferred: cloud_sync -->

When ticked, calibration files and uncalibrated light frames are deleted from local storage once they are safely backed up to the cloud, saving disk space. Master calibration frames and processed or stacked images are never deleted.

## Auto-Calibration

How the Library makes master calibration frames automatically.

## Min Files per Master

The fewest calibration frames needed to build a master frame, 2 to 100. More frames make a better master (3–10 is recommended).

## Stacked Images

What is made along with a stack or color image (the **Processing** tab).

## Create full size Image JPG

When ticked, every stack is also saved as a JPG at its full size, beside the FITS file and with the same name. This covers **Stack** on Library › Sessions, the **Stack** session block, automatic stacking, color images (**LRGB Color Image**, **SHO Color Image** and recipes that combine filters) and the images finishing recipes make. The single-filter stacks made on the way to an LRGB or SHO image, and the stacks made for photometry, get no JPG. The JPG is stretched as the thumbnails are; the FITS file is not changed. Making the image again replaces the JPG. Off by default.

## Show Progress Dialogs

Shows progress windows while masters are built. Turn off for unattended processing.

## Celestron Origin Configuration

The address of your Celestron Origin smart telescope, used by **Download** on the Images screen.

## Hostname/IP

The Origin's IP address or hostname, for example 192.168.1.208 (its own hotspot address, used when this is blank). Download connects over FTP and fetches the raw FITS files from the telescope's RawData folder.

## SFTP Server

An SFTP server you download images from (for example a telescope computer or a network drive), also used by **Download**.

## SFTP Username
<!-- keys: sftp-server-username -->
The account on the SFTP server.

## SFTP Password
<!-- keys: sftp-server-password -->
The account's password, kept in your operating system's keychain rather than in a settings file. Leave empty to use a key file or your SSH agent instead.

## Key file

A private key file to log in with, if you use one instead of a password. Optional.

## Remote folder

The folder on the server to search, including its sub-folders, for FITS files.

## SFTP Port
<!-- keys: sftp-server-port -->
The server's SFTP port. 22 is the standard.

## Only connect to servers already in known_hosts

When off, a server you have not connected to before is accepted and its fingerprint logged, which is fine on a home or observatory network. Turn it on for any server reached over the internet.
